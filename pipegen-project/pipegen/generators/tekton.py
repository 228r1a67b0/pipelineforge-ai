"""Tekton: one Pipeline with inline tasks, sharing a workspace."""
import yaml

from ..spec import PipelineSpec
from . import common as c

PATH = "tekton/pipeline.yaml"
WS = "$(workspaces.source.path)"


def _step(name, image, commands, env=None):
    step = {"name": name, "image": image, "workingDir": WS,
            "script": "\n".join(["#!/bin/sh", "set -e"] + commands)}
    if env:
        step["env"] = env
    return step


def _task(name, steps, after=None):
    task = {"name": name, "workspaces": [{"name": "source", "workspace": "source"}],
            "taskSpec": {"workspaces": [{"name": "source"}], "steps": steps}}
    if after:
        task["runAfter"] = after
    return task


def _secret(name, secret, key):
    return {"name": name, "valueFrom": {"secretKeyRef": {"name": secret, "key": key}}}


def render(s: PipelineSpec) -> str:
    clone = _task("clone", [_step("git", "alpine/git:v2.49.1", [
        'git clone "$(params.repo-url)" .', 'git checkout "$(params.revision)"'])])
    tasks = [clone,
             _task("unit-test", [_step("test", c.image(s), c.install(s) + c.test(s) or ["echo no tests"])], ["clone"]),
             _task("sast", [_step("semgrep", c.SEMGREP_IMAGE, [c.SEMGREP_LINK_SRC, c.SEMGREP])], ["clone"])]

    if s.sca_tool == "snyk":
        env, commands = [], []
        if s.secrets_backend == "vault":
            env = [{"name": "VAULT_ADDR", "value": "$(params.vault-addr)"}]
            commands = [
                "apt-get update && apt-get install -y jq",
                'JWT=$(cat /var/run/secrets/kubernetes.io/serviceaccount/token)',
                f'VAULT_TOKEN=$(curl -sf -d "{{\\"role\\":\\"{s.app_name}-ci\\",\\"jwt\\":\\"$JWT\\"}}" '
                '"$VAULT_ADDR/v1/auth/kubernetes/login" | jq -r .auth.client_token)',
                'export SNYK_TOKEN=$(curl -sf -H "X-Vault-Token: $VAULT_TOKEN" '
                f'"$VAULT_ADDR/v1/secret/data/ci/{s.app_name}" | jq -r .data.data.SNYK_TOKEN)']
        else:
            env = [_secret("SNYK_TOKEN", "snyk", "token")]
        setup = c.install(s)
        if s.language != "node":
            setup = ["apt-get update && apt-get install -y nodejs npm"] + setup
        sca = _step("snyk", c.image(s), commands + setup + ["npx --yes snyk@1 test --severity-threshold=high"], env)
    else:
        sca = _step("trivy", c.TRIVY_IMAGE, [f"trivy {c.TRIVY_FS}"])
    tasks.append(_task("sca", [sca], ["clone"]))

    gates = ["unit-test", "sast", "sca"]
    ref = f"$(params.registry)/{s.app_name}:$(params.revision)"
    deploying = s.deploy_target == "eks"
    if s.docker:
        build = _step("build", "quay.io/buildah/stable:v1.40", [
            f"buildah --storage-driver=vfs bud -t {s.app_name} .",
            f"buildah --storage-driver=vfs push {s.app_name} docker-archive:{WS}/image.tar"])
        build["securityContext"] = {"privileged": True}
        steps = [build, _step("scan", c.TRIVY_IMAGE, [f"trivy {c.TRIVY_IMG} --input {WS}/image.tar"])]
        if deploying:
            aws_env = [_secret("AWS_ACCESS_KEY_ID", "aws", "access-key-id"),
                       _secret("AWS_SECRET_ACCESS_KEY", "aws", "secret-access-key")]
            steps += [_step("ecr-password", "amazon/aws-cli:2.31.0",
                            [f"aws ecr get-login-password --region {s.aws_region} > {WS}/.ecr"], aws_env),
                      _step("push", "quay.io/skopeo/stable:v1.20",
                            [f'skopeo copy --dest-creds "AWS:$(cat {WS}/.ecr)" docker-archive:{WS}/image.tar "docker://{ref}"',
                             f"rm {WS}/.ecr"])]
        tasks.append(_task("build-and-scan", steps, gates))
        gates = ["build-and-scan"]

    def deploy_task(env_name, after):
        env = [_secret("AWS_ACCESS_KEY_ID", "aws", "access-key-id"),
               _secret("AWS_SECRET_ACCESS_KEY", "aws", "secret-access-key"),
               {"name": f"EKS_CLUSTER_{env_name.upper()}", "value": f"$(params.cluster-{env_name})"}]
        return _task(f"deploy-{env_name}", [_step("deploy", "$(params.deploy-image)",
                                                  c.deploy_commands(s, env_name, ref), env)], after)

    def params(names):
        return [{"name": n, "type": "string"} for n in names]

    def pipeline(name, names, task_list, workspaces=True):
        spec = {"params": params(names)}
        if workspaces:
            spec["workspaces"] = [{"name": "source"}]
        spec["tasks"] = task_list
        return {"apiVersion": "tekton.dev/v1", "kind": "Pipeline", "metadata": {"name": name}, "spec": spec}

    names = ["repo-url", "revision"]
    if s.sca_tool == "snyk" and s.secrets_backend == "vault":
        names.append("vault-addr")
    if deploying:
        names += ["registry", "deploy-image"]
    extra = []
    if "staging" in s.environments:
        tasks.append(deploy_task("staging", gates))
        names.append("cluster-staging")
    if "production" in s.environments:
        # Tekton has no built-in approval. Production is a separate pipeline that only
        # approvers may start: enforce that with Kubernetes RBAC.
        extra.append(pipeline(f"{s.app_name}-promote-production",
                              ["revision", "registry", "deploy-image", "cluster-production"],
                              [deploy_task("production", None)]))

    docs = [pipeline(f"{s.app_name}-ci", names, tasks)] + extra
    return "# Generated by pipegen. Review before merging.\n" + yaml.safe_dump_all(docs, sort_keys=False, width=200)
