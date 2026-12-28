"""Commands and pinned tool versions shared by all platforms."""
from ..spec import PipelineSpec

# Trivy was hit by a supply-chain attack in March 2026 (GHSA-69fq-xp46-6x23).
# Pin exact versions; never use "latest" or a movable tag.
TRIVY_IMAGE = "aquasec/trivy:0.69.3"
TRIVY_ACTION = "aquasecurity/trivy-action@ed142fd0673e97e23eac54620cfb913e5ce36c25"  # v0.36.0
SEMGREP_IMAGE = "semgrep/semgrep"
SEMGREP = "semgrep scan --config p/default --error"
# Inside the Semgrep image (GitLab, Tekton) the code is not in /src, so point /src at it.
SEMGREP_LINK_SRC = '[ "$PWD" = /src ] || { rmdir /src 2>/dev/null || true; ln -sfn "$PWD" /src; }'
TRIVY_FS = "fs --scanners vuln --severity HIGH,CRITICAL --exit-code 1 ."
TRIVY_IMG = "image --severity HIGH,CRITICAL --ignore-unfixed --exit-code 1"


def install(s: PipelineSpec) -> list[str]:
    if s.language == "node":
        if s.package_manager in ("yarn", "pnpm"):
            flag = " --frozen-lockfile" if s.has_lockfile else ""
            return ["corepack enable", f"{s.package_manager} install{flag}"]
        return ["npm ci" if s.has_lockfile else "npm install"]
    if s.language == "python":
        req = "pip install -r requirements.txt" if s.has_lockfile else "pip install ."
        return [req] + (["pip install pytest"] if s.run_tests else [])
    if s.language == "go":
        return ["go mod download"]
    return []  # Maven and Gradle resolve dependencies while testing


def build(s: PipelineSpec) -> list[str]:
    """Front-end frameworks need a production build as well as tests."""
    if s.language != "node" or s.framework not in ("next", "react"):
        return []
    return [{"yarn": "yarn run build", "pnpm": "pnpm run --if-present build"}.get(
        s.package_manager, "npm run build --if-present")]


def test(s: PipelineSpec) -> list[str]:
    if not s.run_tests:
        return build(s)
    python = "python manage.py test" if s.framework == "django" else "python -m pytest"
    return build(s) + [{
        "node": f"{s.package_manager} test",
        "python": python,
        "java": "mvn -B verify" if s.package_manager == "maven" else "./gradlew test",
        "go": "go test ./...",
    }[s.language]]


def image(s: PipelineSpec) -> str:
    v = s.language_version
    return {"node": f"node:{v}", "python": f"python:{v}",
            "java": f"maven:3-eclipse-temurin-{v}" if s.package_manager == "maven" else f"eclipse-temurin:{v}",
            "go": f"golang:{v}"}[s.language]


def deploy_commands(s: PipelineSpec, env: str, image_ref: str) -> list[str]:
    return [
        f'aws eks update-kubeconfig --region {s.aws_region} --name "$EKS_CLUSTER_{env.upper()}"',
        f'kubectl -n {env} set image deployment/{s.app_name} {s.app_name}="{image_ref}"',
        f"kubectl -n {env} rollout status deployment/{s.app_name} --timeout=180s",
    ]
