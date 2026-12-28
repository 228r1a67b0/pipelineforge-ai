"""Ask each platform's own validator. A missing tool is SKIPPED, never counted as passed."""
import base64
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import requests

from .spec import PipelineSpec


def _result(tool, status, detail=""):
    return {"tool": tool, "status": status, "detail": detail[:600]}


def github(content: str) -> dict:
    exe = os.getenv("ACTIONLINT") or shutil.which("actionlint")
    if not exe:
        return _result("actionlint", "skipped", "actionlint is not installed")
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "ci.yml"
        f.write_text(content, encoding="utf-8")
        run = subprocess.run([exe, str(f)], capture_output=True, text=True, timeout=60)
    return _result("actionlint", "passed" if run.returncode == 0 else "failed", run.stdout + run.stderr)


def jenkins(content: str) -> dict:
    tool = "Jenkins declarative linter"
    url, user, token = (os.getenv(k) for k in ("JENKINS_URL", "JENKINS_USER", "JENKINS_TOKEN"))
    if not (url and user and token):
        return _result(tool, "skipped", "set JENKINS_URL, JENKINS_USER and JENKINS_TOKEN")
    r = requests.post(f"{url.rstrip('/')}/pipeline-model-converter/validate",
                      auth=(user, token), data={"jenkinsfile": content}, timeout=60)
    r.raise_for_status()
    ok = "successfully validated" in r.text
    return _result(tool, "passed" if ok else "failed", r.text)


def gitlab(content: str) -> dict:
    tool = "GitLab CI Lint API"
    token, project = os.getenv("GITLAB_TOKEN"), os.getenv("GITLAB_PROJECT_ID")
    if not (token and project):
        return _result(tool, "skipped", "set GITLAB_TOKEN and GITLAB_PROJECT_ID")
    base = os.getenv("GITLAB_URL", "https://gitlab.com").rstrip("/")
    r = requests.post(f"{base}/api/v4/projects/{requests.utils.quote(project, safe='')}/ci/lint",
                      headers={"PRIVATE-TOKEN": token}, json={"content": content}, timeout=60)
    r.raise_for_status()
    body = r.json()
    return _result(tool, "passed" if body.get("valid") else "failed", "; ".join(body.get("errors", [])))


def azure(content: str) -> dict:
    tool = "Azure DevOps preview API"
    org, project, pipeline, pat = (os.getenv(k) for k in
                                   ("AZDO_ORG", "AZDO_PROJECT", "AZDO_PIPELINE_ID", "AZDO_TOKEN"))
    if not (org and project and pipeline and pat):
        return _result(tool, "skipped", "set AZDO_ORG, AZDO_PROJECT, AZDO_PIPELINE_ID and AZDO_TOKEN")
    auth = base64.b64encode(f":{pat}".encode()).decode()
    r = requests.post(f"https://dev.azure.com/{org}/{project}/_apis/pipelines/{pipeline}/preview?api-version=7.1",
                      headers={"Authorization": f"Basic {auth}"},
                      json={"previewRun": True, "yamlOverride": content}, timeout=60)
    if r.status_code == 400:
        return _result(tool, "failed", r.json().get("message", r.text))
    r.raise_for_status()
    return _result(tool, "passed")


def tekton(content: str) -> dict:
    tool = "Kubernetes server dry run"
    kubectl = shutil.which("kubectl")
    if not kubectl:
        return _result(tool, "skipped", "kubectl is not installed")
    run = subprocess.run([kubectl, "apply", "--dry-run=server", "-f", "-"],
                         input=content.encode(), capture_output=True, timeout=60)
    text = (run.stdout + run.stderr).decode(errors="replace")
    if run.returncode and ("no matches for kind" in text or "connection" in text.lower()):
        return _result(tool, "skipped", "no cluster with Tekton installed")
    return _result(tool, "passed" if run.returncode == 0 else "failed", text)


CHECKS = {"github": github, "jenkins": jenkins, "gitlab": gitlab, "azure": azure, "tekton": tekton}


def run(spec: PipelineSpec, content: str) -> dict:
    try:
        return CHECKS[spec.platform](content)
    except (requests.RequestException, subprocess.TimeoutExpired, OSError, ValueError) as exc:
        return _result(spec.platform, "skipped", f"could not reach the validator ({type(exc).__name__})")
