"""Vault over its HTTP API (KV version 2 mounted at secret/)."""
import os

import requests

APP_KEYS = ("GEMINI_API_KEY", "GITHUB_TOKEN", "GITLAB_TOKEN", "JENKINS_USER", "JENKINS_TOKEN", "AZDO_TOKEN")


def configured() -> bool:
    return bool(os.getenv("VAULT_ADDR") and os.getenv("VAULT_TOKEN"))


def read(path: str) -> dict:
    """Return the secret's key/values, or {} when it does not exist."""
    r = requests.get(f"{os.environ['VAULT_ADDR'].rstrip('/')}/v1/secret/data/{path}",
                     headers={"X-Vault-Token": os.environ["VAULT_TOKEN"]}, timeout=10)
    if r.status_code == 404:
        return {}
    r.raise_for_status()
    return r.json()["data"]["data"]


def load_app_secrets() -> str:
    """Copy the app's own keys from secret/pipegen into the environment."""
    if not configured():
        return "Vault: not configured"
    try:
        secrets = read("pipegen")
    except (requests.RequestException, KeyError, ValueError) as exc:
        return f"Vault: unreachable ({type(exc).__name__})"
    loaded = [k for k in APP_KEYS if secrets.get(k) and not os.getenv(k)]
    for key in loaded:
        os.environ[key] = secrets[key]
    return f"Vault: loaded {', '.join(loaded) or 'no new keys'}"


def pipeline_secret_check(app_name: str) -> dict:
    tool = "Vault secret for the pipeline"
    if not configured():
        return {"tool": tool, "status": "skipped", "detail": "set VAULT_ADDR and VAULT_TOKEN"}
    try:
        ok = bool(read(f"ci/{app_name}").get("SNYK_TOKEN"))
    except (requests.RequestException, KeyError, ValueError) as exc:
        return {"tool": tool, "status": "skipped", "detail": f"Vault unreachable ({type(exc).__name__})"}
    return {"tool": tool, "status": "passed" if ok else "failed",
            "detail": f"secret/ci/{app_name} {'has' if ok else 'is missing'} SNYK_TOKEN"}
