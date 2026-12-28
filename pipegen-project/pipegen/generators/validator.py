"""Dry run: check structure, shell syntax and security policy before any PR."""
import re
import shutil
import subprocess

import yaml

from .spec import PipelineSpec

SECRET = re.compile(r"AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{36}|-----BEGIN [A-Z ]*PRIVATE KEY"
                    r"|(?i:password|token|secret_key)\s*[:=]\s*['\"][A-Za-z0-9+/_-]{12,}['\"]")


def _has_bash() -> bool:
    """Windows may ship a bash.exe stub that cannot run anything, so try it first."""
    path = shutil.which("bash")
    if not path:
        return False
    try:
        return subprocess.run([path, "-c", "exit 0"], capture_output=True, timeout=20).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _scripts(node):
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "run" and isinstance(value, str):
                yield value
            elif key in ("bash", "script") and isinstance(value, str):
                yield value
            elif key == "script" and isinstance(value, list):
                yield "\n".join(value)
            else:
                yield from _scripts(value)
    elif isinstance(node, list):
        for item in node:
            yield from _scripts(item)


def validate(spec: PipelineSpec, content: str) -> list[dict]:
    checks = []

    def check(name, ok):
        checks.append({"name": name, "ok": bool(ok)})

    doc = None
    if spec.platform == "jenkins":
        check("Jenkinsfile braces are balanced", content.count("{") == content.count("}"))
        scripts = re.findall(r"sh '''\n(.*?)\n'''", content, re.S)
    else:
        try:
            docs = list(yaml.safe_load_all(content))
        except yaml.YAMLError:
            docs = []
        doc = docs[0] if docs else None
        check("YAML parses", isinstance(doc, dict))
        if not isinstance(doc, dict):
            return checks
        scripts = list(_scripts(docs))

    if _has_bash():
        # Send bytes so Windows does not turn line endings into CRLF.
        check("Shell steps pass syntax check (bash -n)", all(
            subprocess.run([shutil.which("bash"), "-n"], input=s.encode(), capture_output=True).returncode == 0
            for s in scripts))

    if spec.platform == "github" and doc:
        jobs = doc.get("jobs", {})
        check("Every 'needs' points to a real job",
              all(n in jobs for j in jobs.values() for n in j.get("needs", [])))

    check("SAST (Semgrep) present", "semgrep scan" in content)
    check("Dependency scan present", ("snyk@1 test" in content) if spec.sca_tool == "snyk"
          else any(m in content for m in ("scan-type: fs", "trivy fs", " fs --scanners")))
    if spec.docker:
        check("Container scan present", "Trivy" in content or "trivy:" in content)
    if "production" in spec.environments:
        gate = {"github": "environment: production", "gitlab": "when: manual",
                "jenkins": "Deploy to production?", "azure": "environment: production",
                "tekton": "promote-production"}[spec.platform]
        check("Production approval gate present", gate in content)
    check("No hardcoded secrets", not SECRET.search(content))
    check("No 'latest' image tags", not re.search(r"(image:|image ')\s*[\w./-]+:latest", content))
    return checks


def setup_notes(spec: PipelineSpec) -> list[str]:
    """What a human must configure; a generator cannot do these."""
    notes = []
    if spec.sca_tool == "snyk":
        where = "Vault" if spec.secrets_backend == "vault" else "the CI secret store"
        notes.append(f"Put SNYK_TOKEN in {where}.")
        if spec.secrets_backend == "vault":
            notes.append("Vault needs a JWT auth role for this repo and a reachable VAULT_ADDR.")
    if spec.deploy_target == "eks":
        notes.append(f"Create the ECR repository '{spec.app_name}' and a Kubernetes Deployment per environment.")
        notes.append("Set AWS role/registry and EKS cluster names as CI variables.")
    extra = {"azure": "In Azure DevOps add an Approval check to each protected environment and set the pipeline variables.",
             "tekton": "Restrict who can start the promote-production pipeline with Kubernetes RBAC."}
    if spec.platform in extra:
        notes.append(extra[spec.platform])
    if "production" in spec.environments and spec.platform == "github":
        notes.append("In GitHub > Settings > Environments > production, add required reviewers. "
                     "Without this the job deploys with no approval.")
    return notes
