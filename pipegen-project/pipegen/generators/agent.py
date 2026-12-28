"""The agent loop: understand -> detect -> ask -> enforce -> generate -> validate."""
import hashlib

from . import platform_check, vault
from .detector import detect
from .generators import generate
from .guardrails import enforce, questions
from .parser import apply, parse, rule_parse
from .spec import PipelineSpec
from .validator import setup_notes, validate


class Agent:
    def __init__(self, repo: str | None = None):
        self.spec = PipelineSpec()
        self.detected: dict = {}
        if repo:
            self.detected = detect(repo)
            self.spec, _ = apply(self.spec, self.detected)

    def chat(self, message: str) -> dict:
        self.spec, notes, engine = parse(message, self.spec)
        asks = questions(self.spec)
        reply = {"engine": engine, "detected": self.detected, "questions": asks, "notes": notes}
        if asks:
            return reply
        final, policy = enforce(self.spec)
        path, content = generate(final)
        checks = validate(final, content)
        platform = [platform_check.run(final, content)]
        if final.sca_tool == "snyk" and final.secrets_backend == "vault":
            platform.append(vault.pipeline_secret_check(final.app_name))
        valid = all(c["ok"] for c in checks) and not any(p["status"] == "failed" for p in platform)
        reply.update(notes=notes + policy, path=path, content=content, checks=checks,
                     platform_checks=platform, valid=valid, setup=setup_notes(final),
                     sha256=hashlib.sha256(content.encode()).hexdigest(),
                     spec=final.model_dump())
        return reply


__all__ = ["Agent", "rule_parse"]
