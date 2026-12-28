"""PipelineSpec: the contract between language understanding and YAML generation.

The LLM / parser may only fill in this object. It never writes YAML or shell, so a
bad or malicious prompt cannot inject commands into the pipeline.
"""
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

Platform = Literal["github", "gitlab", "jenkins", "azure", "tekton"]
Language = Literal["node", "python", "java", "go"]
SAFE_NAME = r"^[a-z0-9][a-z0-9-]{0,62}$"


class PipelineSpec(BaseModel):
    model_config = ConfigDict(validate_assignment=True)

    app_name: str = Field("my-service", pattern=SAFE_NAME)
    platform: Optional[Platform] = None
    language: Optional[Language] = None
    language_version: Optional[str] = Field(None, pattern=r"^\d+(\.\d+){0,2}$")
    framework: Optional[str] = None
    package_manager: Optional[Literal["npm", "yarn", "pnpm", "pip", "maven", "gradle", "go"]] = None
    has_lockfile: bool = True
    run_tests: bool = True
    docker: Optional[bool] = None
    deploy_target: Optional[Literal["eks", "none"]] = None
    environments: list[Literal["staging", "production"]] = []
    main_branch: str = Field("main", pattern=r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,100}$")
    aws_region: str = Field("ap-south-1", pattern=r"^[a-z]{2}-[a-z]+-\d$")
    sca_tool: Literal["snyk", "trivy"] = "snyk"
    secrets_backend: Literal["vault", "platform"] = "vault"

    # Security policy. Set only by guardrails, never by the user or the LLM.
    security_scans: list[str] = []
    production_approval: bool = True


DEFAULT_VERSION = {"node": "24", "python": "3.13", "java": "21", "go": "1.26"}
