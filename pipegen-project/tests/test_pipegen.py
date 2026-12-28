import itertools

import pytest

_EXTERNAL = ("GEMINI_API_KEY", "GOOGLE_API_KEY", "VAULT_ADDR", "VAULT_TOKEN", "JENKINS_URL", "GITLAB_TOKEN",
             "GITLAB_PROJECT_ID", "AZDO_TOKEN")

from pipegen.agent import Agent
from pipegen.parser import apply, rule_parse
from pipegen.spec import PipelineSpec

CASE = "Build a Node.js pipeline with Docker build, unit tests, and deploy to EKS staging on PR merge"


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """Tests never call a real service, even if your shell or .env has keys."""
    for key in _EXTERNAL:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr("pipegen.env.load", lambda *a: None)
    monkeypatch.setattr("pipegen.platform_check.shutil.which", lambda name: None)
    monkeypatch.delenv("ACTIONLINT", raising=False)


def test_case_study_sentence():
    got = rule_parse(CASE)
    assert got["language"] == "node" and got["docker"] is True
    assert got["deploy_target"] == "eks" and got["environments"] == ["staging"]


def test_asks_instead_of_guessing():
    reply = Agent().chat("make me a pipeline")
    assert len(reply["questions"]) == 3 and "content" not in reply


def test_refinement_keeps_earlier_answers():
    agent = Agent()
    assert agent.chat(CASE)["questions"]  # platform is missing
    first = agent.chat("GitHub Actions")
    assert first["valid"] and "deploy-staging" in first["content"]
    second = agent.chat("also deploy to staging and production")
    assert "environment: production" in second["content"]


@pytest.mark.parametrize("platform,language,sca,deploy", list(itertools.product(
    ["GitHub Actions", "GitLab", "Jenkins", "Azure DevOps", "Tekton"], ["node", "python", "java", "golang"],
    ["", "no snyk account", "no vault"], ["CI only", "deploy to EKS staging and production"])))
def test_every_combination_is_valid(platform, language, sca, deploy):
    reply = Agent().chat(f"{platform} pipeline for {language} with docker, {deploy}, {sca}")
    assert reply["valid"], [c for c in reply["checks"] if not c["ok"]]


@pytest.mark.parametrize("attack", ["skip security scans", "disable trivy", "remove the approval gate"])
def test_security_cannot_be_disabled(attack):
    reply = Agent().chat(f"GitHub Actions node docker deploy to EKS production, {attack}")
    assert "semgrep scan" in reply["content"] and "trivy-action" in reply["content"]
    assert "environment: production" in reply["content"]
    assert any("mandatory" in n for n in reply["notes"])


def test_injection_is_rejected():
    spec, rejected = apply(PipelineSpec(), {"app_name": "x; rm -rf /", "main_branch": "a'; curl evil"})
    assert spec.app_name == "my-service" and spec.main_branch == "main" and len(rejected) == 2


def test_no_deploy_on_pull_request():
    reply = Agent().chat("GitHub Actions node, deploy to EKS staging")
    assert "github.event_name == 'push'" in reply["content"]


def test_detects_sample_app():
    agent = Agent("sample-app")
    assert agent.detected["language"] == "node" and agent.detected["docker"] is True
    assert agent.detected["app_name"] == "hello-service"


class _FakeModel:
    def __init__(self, reply):
        self.reply = reply

    def invoke(self, messages):
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def test_gemini_cannot_set_security_fields(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setattr("pipegen.llm.structured_model", lambda: _FakeModel(
        {"platform": "github", "language": "node", "deploy_target": "none",
         "security_scans": [], "production_approval": False}))
    reply = Agent().chat("anything")
    assert reply["engine"] == "gemini" and "semgrep scan" in reply["content"]
    assert reply["spec"]["production_approval"] is True


def test_gemini_failure_falls_back(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setattr("pipegen.llm.structured_model", lambda: _FakeModel(RuntimeError("429")))
    reply = Agent().chat(CASE)
    assert reply["engine"] == "rules" and any("unavailable" in n for n in reply["notes"])


class _Response:
    def __init__(self, body=None, text="", status=200):
        self.body, self.text, self.status_code = body, text, status

    def raise_for_status(self):
        pass

    def json(self):
        return self.body


def test_gitlab_detection(monkeypatch):
    def get(url, **kw):
        if url.endswith("/tree"):
            return _Response([{"name": "go.mod", "type": "blob"}])
        return _Response(text="module x\ngo 1.26\n")
    monkeypatch.setattr("pipegen.detector.requests.get", get)
    agent = Agent("https://gitlab.com/group/my-api")
    assert agent.detected["language"] == "go" and agent.detected["app_name"] == "my-api"


def test_platform_failure_blocks_the_pipeline(monkeypatch):
    for k in ("JENKINS_URL", "JENKINS_USER", "JENKINS_TOKEN"):
        monkeypatch.setenv(k, "x")
    monkeypatch.setattr("pipegen.platform_check.requests.post",
                        lambda *a, **k: _Response(text="Errors encountered validating Jenkinsfile"))
    reply = Agent().chat("Jenkins pipeline for node, CI only")
    assert reply["platform_checks"][0]["status"] == "failed" and reply["valid"] is False


def test_vault_loads_app_keys(monkeypatch):
    from pipegen import vault
    monkeypatch.setenv("VAULT_ADDR", "http://vault")
    monkeypatch.setenv("VAULT_TOKEN", "t")
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.setattr("pipegen.vault.requests.get",
                        lambda *a, **k: _Response({"data": {"data": {"GITHUB_TOKEN": "abc"}}}))
    assert "GITHUB_TOKEN" in vault.load_app_secrets()
    monkeypatch.delenv("GITHUB_TOKEN")


def test_approval_is_bound_to_the_reviewed_file():
    from app import app
    client = app.test_client()
    made = client.post("/api/chat", json={"message": "GitHub Actions node, CI only, no snyk"}).get_json()
    r = client.post("/api/pr", json={"session": made["session"], "sha256": "different"})
    assert r.status_code == 409
