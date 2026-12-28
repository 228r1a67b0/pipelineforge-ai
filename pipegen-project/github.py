import yaml

from ..spec import PipelineSpec
from . import common as c

PATH = ".github/workflows/ci-cd.yml"


class _Dumper(yaml.SafeDumper):
    def ignore_aliases(self, data):
        return True


def _str(dumper, value):
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style="|" if "\n" in value else None)


_Dumper.add_representer(str, _str)

CHECKOUT = {"uses": "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1"}


def _setup(s: PipelineSpec) -> dict:
    v = s.language_version
    return {
        "node": {"uses": "actions/setup-node@249970729cb0ef3589644e2896645e5dc5ba9c38", "with": {"node-version": v}},
        "python": {"uses": "actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0", "with": {"python-version": v}},
        "java": {"uses": "actions/setup-java@d1374f8ac74474200d16ef8ecee22c7ae7a51880", "with": {"distribution": "temurin", "java-version": v}},
        "go": {"uses": "actions/setup-go@d8cbb8045d7f43706b9177cceb36c1f91a6644d5", "with": {"go-version": v}},
    }[s.language]


def _aws() -> list[dict]:
    return [{"name": "AWS login (OIDC, no stored keys)", "uses": "aws-actions/configure-aws-credentials@789683517d297d8e6dae7a179e3ab5483a61a739",
             "with": {"role-to-assume": "${{ vars.AWS_ROLE_ARN }}", "aws-region": "${{ env.AWS_REGION }}"}},
            {"name": "ECR login", "id": "ecr", "uses": "aws-actions/amazon-ecr-login@4e2d8e39d7a39068ab482ed3757ebcfbe06f5e47"}]


def render(s: PipelineSpec) -> str:
    jobs: dict = {}
    steps = [CHECKOUT, _setup(s)]
    if c.install(s):
        steps.append({"name": "Install dependencies", "run": "\n".join(c.install(s))})
    if c.test(s):
        steps.append({"name": "Unit tests", "run": "\n".join(c.test(s))})
    jobs["test"] = {"runs-on": "ubuntu-latest", "steps": steps}

    jobs["sast"] = {"name": "SAST (Semgrep)", "runs-on": "ubuntu-latest",
                    "container": {"image": c.SEMGREP_IMAGE},
                    "steps": [CHECKOUT, {"run": c.SEMGREP}]}

    if s.sca_tool == "snyk":
        sca = [CHECKOUT, _setup(s)]
        if c.install(s):
            sca.append({"run": "\n".join(c.install(s))})
        token = "${{ secrets.SNYK_TOKEN }}"
        job = {"name": "SCA (Snyk)", "runs-on": "ubuntu-latest"}
        if s.secrets_backend == "vault":
            job["permissions"] = {"contents": "read", "id-token": "write"}
            sca.append({"name": "Read SNYK_TOKEN from Vault", "id": "vault", "uses": "hashicorp/vault-action@892a26828f195e65540a40b4768ae4571f51ebfc",
                        "with": {"url": "${{ vars.VAULT_ADDR }}", "method": "jwt", "role": f"{s.app_name}-ci",
                                 "secrets": f"secret/data/ci/{s.app_name} SNYK_TOKEN | SNYK_TOKEN"}})
            token = "${{ steps.vault.outputs.SNYK_TOKEN }}"
        sca.append({"name": "Snyk test", "run": "npx --yes snyk@1 test --severity-threshold=high",
                    "env": {"SNYK_TOKEN": token}})
        jobs["sca"] = {**job, "steps": sca}
    else:
        jobs["sca"] = {"name": "SCA (Trivy)", "runs-on": "ubuntu-latest", "steps": [
            CHECKOUT, {"uses": c.TRIVY_ACTION, "with": {
                "version": "v0.69.3", "scan-type": "fs", "scanners": "vuln",
                "severity": "HIGH,CRITICAL", "exit-code": "1"}}]}

    deploying = s.deploy_target == "eks"
    on_main = f"github.event_name == 'push' && github.ref == 'refs/heads/{s.main_branch}'"
    ref = f"${{{{ steps.ecr.outputs.registry }}}}/{s.app_name}:${{{{ github.sha }}}}"

    if s.docker:
        build = [CHECKOUT,
                 {"name": "Build image", "run": f"docker build -t {s.app_name}:${{{{ github.sha }}}} ."},
                 {"name": "Container scan (Trivy)", "uses": c.TRIVY_ACTION, "with": {
                     "version": "v0.69.3", "image-ref": f"{s.app_name}:${{{{ github.sha }}}}",
                     "severity": "HIGH,CRITICAL", "ignore-unfixed": True, "exit-code": "1"}}]
        job = {"needs": ["test", "sast", "sca"], "runs-on": "ubuntu-latest"}
        if deploying:
            job["permissions"] = {"contents": "read", "id-token": "write"}
            build += [{**step, "if": on_main} for step in _aws()]
            build.append({"name": "Push image", "if": on_main, "env": {"IMAGE": ref},
                          "run": f'docker tag {s.app_name}:${{{{ github.sha }}}} "$IMAGE"\ndocker push "$IMAGE"'})
        jobs["build"] = {**job, "steps": build}

    previous = "build"
    for env in s.environments:
        jobs[f"deploy-{env}"] = {
            "needs": [previous], "if": on_main, "runs-on": "ubuntu-latest",
            # Required reviewers on this GitHub environment form the approval gate.
            "environment": env,
            "concurrency": {"group": f"deploy-{env}"},
            "permissions": {"contents": "read", "id-token": "write"},
            "steps": _aws() + [{
                "name": f"Deploy to EKS {env}",
                "env": {"IMAGE": ref, f"EKS_CLUSTER_{env.upper()}": f"${{{{ vars.EKS_CLUSTER_{env.upper()} }}}}"},
                "run": "\n".join(c.deploy_commands(s, env, "$IMAGE"))}]}
        previous = f"deploy-{env}"

    workflow = {"name": f"{s.app_name} CI/CD",
                "on": {"pull_request": {"branches": [s.main_branch]}, "push": {"branches": [s.main_branch]}},
                "permissions": {"contents": "read"}}
    if deploying:
        workflow["env"] = {"AWS_REGION": s.aws_region}
    workflow["jobs"] = jobs
    text = yaml.dump(workflow, Dumper=_Dumper, sort_keys=False, width=110)
    return "# Generated by pipegen. Review before merging.\n" + text.replace("'on':", "on:", 1)
