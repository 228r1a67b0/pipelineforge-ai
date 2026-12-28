"""Fill defaults, enforce policy, and decide what still needs to be asked."""
from .spec import DEFAULT_VERSION, PipelineSpec


def questions(spec: PipelineSpec) -> list[str]:
    """Things we will not guess. Generation waits until these are answered."""
    qs = []
    if not spec.platform:
        qs.append("Which CI/CD tool: GitHub Actions, GitLab CI, Jenkins, Azure DevOps or Tekton?")
    if not spec.language:
        qs.append("Which language: Node.js, Python, Java or Go?")
    if spec.deploy_target is None:
        qs.append("Should it deploy to EKS, or is it CI only?")
    return qs


def enforce(spec: PipelineSpec) -> tuple[PipelineSpec, list[str]]:
    s, notes = spec.model_copy(deep=True), []
    s.language_version = s.language_version or DEFAULT_VERSION[s.language]
    s.package_manager = s.package_manager or {"node": "npm", "python": "pip", "java": "maven", "go": "go"}[s.language]
    if s.deploy_target == "eks":
        if not s.environments:
            s.environments = ["staging"]
            notes.append("No environment given: deploying to staging only.")
        s.environments = [e for e in ("staging", "production") if e in s.environments]
        if s.docker is False:
            notes.append("EKS needs a container image, so a Docker build was added.")
        s.docker = True
    else:
        s.environments = []
        s.docker = bool(s.docker)
    s.security_scans = ["sast:semgrep", f"sca:{s.sca_tool}"] + (["container:trivy"] if s.docker else [])
    s.production_approval = True
    notes.append("Security stages injected: " + ", ".join(s.security_scans))
    if "production" in s.environments:
        notes.append("Production requires a manual approval.")
    if s.secrets_backend == "platform":
        notes.append("Warning: using the CI tool's secret store instead of Vault.")
    if not s.run_tests:
        notes.append("Warning: no unit tests will run.")
    return s, notes
