from ..spec import PipelineSpec
from . import azure, github, gitlab, jenkins, tekton

BACKENDS = {"github": github, "gitlab": gitlab, "jenkins": jenkins,
            "azure": azure, "tekton": tekton}


def generate(spec: PipelineSpec) -> tuple[str, str]:
    """Return (file path inside the repo, file content)."""
    backend = BACKENDS[spec.platform]
    return backend.PATH, backend.render(spec)
