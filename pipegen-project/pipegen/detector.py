"""Detect language, framework and tooling from a local folder or a GitHub repo."""
import base64
import json
import os
import re
from pathlib import Path

import requests

MARKERS = ["package.json", "package-lock.json", "yarn.lock", "pnpm-lock.yaml",
           "requirements.txt", "pyproject.toml", "pom.xml", "build.gradle",
           "build.gradle.kts", "go.mod", "Dockerfile"]


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:63] or "my-service"


def github_headers() -> dict:
    headers = {"Accept": "application/vnd.github+json"}
    if os.getenv("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    return headers


def parse_repo(source: str):
    m = re.match(r"^(?:https://github\.com/)([\w.-]+)/([\w.-]+?)(?:\.git)?/?$", source)
    return (m.group(1), m.group(2)) if m else None


def _read_github(owner, repo) -> dict:
    api = f"https://api.github.com/repos/{owner}/{repo}"
    listing = requests.get(f"{api}/contents", headers=github_headers(), timeout=30)
    listing.raise_for_status()
    files = {}
    for item in listing.json():
        if item["name"] in MARKERS:
            body = requests.get(f"{api}/contents/{item['name']}", headers=github_headers(), timeout=30)
            body.raise_for_status()
            files[item["name"]] = base64.b64decode(body.json()["content"]).decode("utf-8", "replace")
    return files


def parse_gitlab(source: str):
    """Return the group/project path of a gitlab.com (or GITLAB_URL) repository."""
    base = os.getenv("GITLAB_URL", "https://gitlab.com").rstrip("/")
    m = re.match(rf"^{re.escape(base)}/((?:[\w.-]+/)+[\w.-]+?)(?:\.git)?/?$", source)
    return m.group(1) if m else None


def gitlab_api(project: str):
    base = os.getenv("GITLAB_URL", "https://gitlab.com").rstrip("/")
    headers = {"PRIVATE-TOKEN": os.environ["GITLAB_TOKEN"]} if os.getenv("GITLAB_TOKEN") else {}
    return f"{base}/api/v4/projects/{requests.utils.quote(project, safe='')}", headers


def _read_gitlab(project: str) -> dict:
    api, headers = gitlab_api(project)
    listing = requests.get(f"{api}/repository/tree", params={"per_page": 100}, headers=headers, timeout=30)
    listing.raise_for_status()
    files = {}
    for item in listing.json():
        if item["name"] in MARKERS and item["type"] == "blob":
            body = requests.get(f"{api}/repository/files/{item['name']}/raw", params={"ref": "HEAD"},
                                headers=headers, timeout=30)
            body.raise_for_status()
            files[item["name"]] = body.text
    return files


def _read_local(path: Path) -> dict:
    return {n: (path / n).read_text(errors="replace") for n in MARKERS if (path / n).is_file()}


def analyse(files: dict) -> dict:
    found: dict = {"docker": "Dockerfile" in files}
    if "package.json" in files:
        try:
            pkg = json.loads(files["package.json"])
        except ValueError:
            pkg = {}
        deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
        found["language"] = "node"
        found["framework"] = next((f for f in ("next", "express", "react") if f in deps), None)
        pm = "yarn" if "yarn.lock" in files else "pnpm" if "pnpm-lock.yaml" in files else "npm"
        found["package_manager"] = pm
        found["has_lockfile"] = any(f in files for f in ("package-lock.json", "yarn.lock", "pnpm-lock.yaml"))
        found["run_tests"] = "test" in pkg.get("scripts", {})
        if pkg.get("name"):
            found["app_name"] = slug(pkg["name"])
    elif "requirements.txt" in files or "pyproject.toml" in files:
        text = (files.get("requirements.txt", "") + files.get("pyproject.toml", "")).lower()
        found["language"] = "python"
        found["framework"] = next((f for f in ("fastapi", "django", "flask") if f in text), None)
        found["package_manager"] = "pip"
        found["has_lockfile"] = "requirements.txt" in files
    elif "pom.xml" in files or "build.gradle" in files or "build.gradle.kts" in files:
        text = "".join(files.get(f, "") for f in ("pom.xml", "build.gradle", "build.gradle.kts"))
        found["language"] = "java"
        found["framework"] = "spring" if "springframework" in text else None
        found["package_manager"] = "maven" if "pom.xml" in files else "gradle"
    elif "go.mod" in files:
        found["language"] = "go"
        found["package_manager"] = "go"
        m = re.search(r"^go (\d+\.\d+)", files["go.mod"], re.M)
        if m:
            found["language_version"] = m.group(1)
    return {k: v for k, v in found.items() if v is not None}


def detect(source: str) -> dict:
    repo = parse_repo(source)
    if repo:
        found = analyse(_read_github(*repo))
        found.setdefault("app_name", slug(repo[1]))
        return found
    project = parse_gitlab(source)
    if project:
        found = analyse(_read_gitlab(project))
        found.setdefault("app_name", slug(project.rsplit("/", 1)[-1]))
        return found
    path = Path(source).expanduser().resolve()
    if not path.is_dir():
        raise ValueError("Repo must be a local folder or a GitHub or GitLab repository URL")
    found = analyse(_read_local(path))
    found.setdefault("app_name", slug(path.name))
    return found
