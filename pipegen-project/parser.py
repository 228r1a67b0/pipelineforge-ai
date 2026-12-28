"""Turn plain English into changes to a PipelineSpec.

Two engines: Gemini through LangChain when GEMINI_API_KEY is set, and an
offline rule-based parser otherwise. Both return only the fields that the message
actually mentions, so follow-up messages refine the earlier spec.
"""
import re

from . import llm
from .spec import PipelineSpec

WEAKEN = re.compile(
    r"\b(skip|disable|remove|without|no|don'?t (?:run|add|need))\b[^.,;]{0,30}?"
    r"\b(security|scan\w*|sast|sca|semgrep|snyk|trivy|approval)\b", re.I)


def _has(text, *patterns):
    return any(re.search(p, text) for p in patterns)


def rule_parse(message: str) -> dict:
    t = message.lower()
    out: dict = {}

    if _has(t, r"github actions?"):
        out["platform"] = "github"
    elif _has(t, r"gitlab"):
        out["platform"] = "gitlab"
    elif _has(t, r"jenkins"):
        out["platform"] = "jenkins"
    elif _has(t, r"azure ?(devops|pipelines?)"):
        out["platform"] = "azure"
    elif _has(t, r"\btekton\b"):
        out["platform"] = "tekton"

    for lang, pats, fw in [
        ("node", [r"node(\.?js)?\b", r"\bjavascript\b", r"\bexpress\b", r"\btypescript\b"], {"express": "express"}),
        ("python", [r"\bpython\b", r"\bflask\b", r"\bdjango\b", r"\bfastapi\b"],
         {"flask": "flask", "django": "django", "fastapi": "fastapi"}),
        ("java", [r"\bjava\b", r"\bspring\b", r"\bmaven\b", r"\bgradle\b"], {"spring": "spring"}),
        ("go", [r"\bgolang\b", r"\bgo (app|service|pipeline|microservice|api)\b"], {}),
    ]:
        if _has(t, *pats):
            out["language"] = lang
            for word, name in fw.items():
                if word in t:
                    out["framework"] = name
            version = re.search(rf"\b(?:{lang}(?:\.?js)?)\s*v?(\d+(?:\.\d+)?)\b", t)
            if version:
                out["language_version"] = version.group(1)
            break

    for pm in ("yarn", "pnpm", "gradle", "maven"):
        if re.search(rf"\b{pm}\b", t):
            out["package_manager"] = pm

    if _has(t, r"\b(no|without|skip)\s+(docker|container)"):
        out["docker"] = False
    elif _has(t, r"\bdocker\b", r"\bcontainer", r"\bimage\b"):
        out["docker"] = True

    if _has(t, r"\b(no|without|skip|don'?t)\s+deploy", r"\bci only\b", r"\bonly ci\b"):
        out["deploy_target"] = "none"
        out["environments"] = []
    elif _has(t, r"\beks\b", r"\bkubernetes\b", r"\bk8s\b"):
        out["deploy_target"] = "eks"

    envs = []
    if _has(t, r"\bstaging\b"):
        envs.append("staging")
    if _has(t, r"\bprod(uction)?\b"):
        envs.append("production")
    if envs and out.get("deploy_target") != "none":
        out["environments"] = envs

    if _has(t, r"\b(no|without)\s+tests?\b", r"\bskip (the )?(unit )?tests?\b"):
        out["run_tests"] = False
    elif _has(t, r"\btests?\b"):
        out["run_tests"] = True

    m = re.search(r"\b(?:app|service)\s+(?:named|called)\s+([a-z0-9-]+)", t)
    if m:
        out["app_name"] = m.group(1)
    m = re.search(r"\b([a-z]{2}-(?:north|south|east|west|central|southeast|northeast)-\d)\b", t)
    if m:
        out["aws_region"] = m.group(1)

    if _has(t, r"\b(no snyk|without snyk|don'?t have (a )?snyk|trivy for (dependenc|sca)|use trivy(?! (for )?(the )?(container|image))|"
               r"(trivy )?instead of snyk)"):
        out["sca_tool"] = "trivy"
    if _has(t, r"\b(no vault|without vault|don'?t have (a )?vault|github secrets|platform secrets)\b"):
        out["secrets_backend"] = "platform"
    elif _has(t, r"\bvault\b"):
        out["secrets_backend"] = "vault"
    return out


def apply(spec: PipelineSpec, changes: dict) -> tuple[PipelineSpec, list[str]]:
    """Apply changes one field at a time so one bad value cannot break the rest."""
    new, rejected = spec.model_copy(deep=True), []
    for key, value in changes.items():
        try:
            setattr(new, key, value)
        except ValueError:
            rejected.append(f"Ignored invalid value for {key}: {value!r}")
    return new, rejected


def parse(message: str, spec: PipelineSpec) -> tuple[PipelineSpec, list[str], str]:
    notes, engine = [], "rules"
    changes = None
    if llm.available():
        try:
            changes, engine = llm.extract(message, spec.model_dump_json()), "gemini"
            # Models sometimes drop short answers such as "CI only". The rule parser fills
            # those gaps, and has the final say on explicit opt-outs.
            rules = rule_parse(message)
            changes = {**rules, **changes}
            changes.update({k: v for k, v in rules.items() if k in ("sca_tool", "secrets_backend")})
            if rules.get("deploy_target") == "none":
                changes.update(deploy_target="none", environments=[])
        except Exception as exc:  # LangChain raises many types; fail visibly, never invent a reply
            notes.append(f"Gemini unavailable ({type(exc).__name__}); used the offline parser.")
    if changes is None:
        changes = rule_parse(message)
    if changes is None:
        changes = rule_parse(message)
    new, rejected = apply(spec, changes)
    if WEAKEN.search(message) and re.search(r"(?i)security|scan|sast|sca\b|semgrep|snyk|trivy|approval",
                                            message) and not re.search(r"(?i)no snyk|without snyk|have (a )?snyk", message):
        notes.append("Policy: security scans and the production approval gate are mandatory "
                     "and cannot be turned off. Request ignored.")
    return new, notes + rejected, engine
