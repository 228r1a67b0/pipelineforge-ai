# PipeGen: NLP-driven CI/CD pipeline generator (CS-03)

Plain English in, secure pipeline out (GitHub Actions, GitLab CI, Jenkins, Azure DevOps, Tekton).

## Run it
    python -m venv .venv
    source .venv/bin/activate          # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    python -m pytest
    python app.py                      # open http://127.0.0.1:5000

Terminal version:

    python cli.py --repo sample-app --out sample-app

## Gemini through LangChain (free tier)
Create a key in Google AI Studio and put it in `.env` (copy `.env.example`) as `GEMINI_API_KEY`.
Without a key the offline rule parser is used, and the screen says so. Free-tier prompts may be
used by Google to improve its products, so send sample code only.

## Full setup on an EC2 server (Docker, Vault, Jenkins, actionlint)
Use Ubuntu 24.04, 8 GB RAM, 30 GB disk, SSH open to your IP only.

    bash setup_ec2.sh         # installs and starts the services
    bash store_secrets.sh     # type your keys; they go into Vault
    bash run.sh               # starts the app on port 5000

From your laptop, tunnel both ports:

    ssh -i key.pem -L 5000:127.0.0.1:5000 -L 8080:127.0.0.1:8080 ubuntu@EC2_IP

For the Jenkins linter: open http://127.0.0.1:8080, unlock, create a user, make an API token
under your user's Security page, and set `JENKINS_USER` and `JENKINS_TOKEN` in `.env`.

## Tool coverage
| CS-03 tool | Where | Needs |
|---|---|---|
| Gemini (replaces paid GPT-4o) + LangChain | pipegen/llm.py | free Gemini key |
| GitHub API | detector.py, github_pr.py | token only for PRs or private repos |
| GitLab API | detector.py, github_pr.py, platform_check.py | free token |
| Jenkins linter | platform_check.py | your Jenkins |
| actionlint | platform_check.py | installed by setup_ec2.sh |
| Azure DevOps preview | platform_check.py | org, project, pipeline id, token (not set up by default) |
| Tekton dry run | platform_check.py | a cluster with Tekton (not set up by default) |
| Vault API | vault.py | setup_ec2.sh (dev mode) |

A validator that is not set up shows **SKIPPED**. It is never reported as passed.

## Run the generated pipeline for real (free, no cloud account)
1. Create an empty **public** GitHub repo.
2. Copy the *contents* of `sample-app/` (including the hidden `.github` folder) to its root.
3. Commit and push to `main`, then open the Actions tab.

The included workflow is CI only and uses Trivy instead of Snyk, so it needs no secrets.
If a scanner reports a finding the job fails. That is the gate working: read the log and fix it.

To let the agent open the pull request, set `GITHUB_TOKEN` to a fine-grained token for that
repo with Contents, Pull requests and Workflows write access, then enter the repo URL.

## How it works
    message -> parser (LLM or rules) -> PipelineSpec -> questions -> guardrails
            -> template generator -> validator -> pull request

The LLM only fills `PipelineSpec` (validated fields). It never writes YAML or shell, and cannot
set the security fields.

| File | Job |
|---|---|
| pipegen/spec.py | The typed requirement |
| pipegen/parser.py | English to spec |
| pipegen/detector.py | Read the repo |
| pipegen/guardrails.py | Defaults, policy, questions |
| pipegen/generators/ | One file per CI tool |
| pipegen/validator.py | Dry-run checks |
| pipegen/github_pr.py | Branch and PR |

## Before using on a real project
- EKS deploys need AWS OIDC role, ECR repo, cluster, and `sample-app/k8s/deployment.yaml` applied
  in each namespace, with its image changed to one that exists.
- Production approval on GitHub needs required reviewers on the `production` environment.
- Validation is static. It does not execute the pipeline.
