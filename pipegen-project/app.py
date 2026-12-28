"""Web UI. Runs on localhost only."""
import uuid

import requests
from flask import Flask, abort, jsonify, render_template, request

from pipegen import env, llm, vault
from pipegen.agent import Agent
from pipegen.github_pr import open_pr

env.load()
print(vault.load_app_secrets())
print("AI engine:", "Gemini via LangChain" if llm.available() else "offline rules (no GEMINI_API_KEY)")
app = Flask(__name__, template_folder="web/templates")
SESSIONS: dict = {}  # in memory: fine for a single-user demo


@app.before_request
def local_only():
    if request.host.split(":")[0] not in ("127.0.0.1", "localhost"):
        abort(403)


@app.get("/")
def home():
    return render_template("index.html")


@app.post("/api/chat")
def chat():
    data = request.get_json()
    message, repo = str(data.get("message", "")).strip(), str(data.get("repo", "")).strip()
    if not message:
        return jsonify(error="Type a requirement first."), 400
    sid = data.get("session")
    session = SESSIONS.get(sid)
    if not session or session["repo"] != repo:
        try:
            session = {"agent": Agent(repo or None), "repo": repo, "last": None}
        except (ValueError, requests.RequestException) as exc:
            return jsonify(error=f"Could not read the repo: {exc}"), 400
        sid = uuid.uuid4().hex
        SESSIONS[sid] = session
    reply = session["agent"].chat(message)
    if "content" in reply:
        session["last"] = reply
    return jsonify(session=sid, **reply)


@app.post("/api/pr")
def pr():
    data = request.get_json()
    session = SESSIONS.get(data.get("session"))
    if not session or not session["last"] or not session["last"]["valid"]:
        return jsonify(error="Generate a valid pipeline first."), 400
    if data.get("sha256") != session["last"]["sha256"]:
        return jsonify(error="The file changed after you reviewed it. Review it again."), 409
    try:
        url = open_pr(session["repo"], session["last"]["path"], session["last"]["content"])
    except (ValueError, requests.RequestException) as exc:
        return jsonify(error=str(exc)), 400
    return jsonify(url=url)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000)
