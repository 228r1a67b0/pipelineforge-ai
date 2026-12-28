#!/usr/bin/env python3
"""Chat with the pipeline agent in a terminal."""
import argparse
from pathlib import Path

from pipegen import env, vault
from pipegen.agent import Agent
from pipegen.github_pr import open_pr


def show(r):
    for n in r["notes"]:
        print(f"  - {n}")
    for q in r["questions"]:
        print(f"  ? {q}")
    if "content" in r:
        print(f"\n----- {r['path']} -----\n{r['content']}-----")
        for c in r["checks"]:
            print(f"  [{'PASS' if c['ok'] else 'FAIL'}] {c['name']}")
        for p in r["platform_checks"]:
            print(f"  [{p['status'].upper()}] {p['tool']}: {p['detail']}")
        for n in r["setup"]:
            print(f"  TODO: {n}")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("prompt", nargs="?", help="requirement in plain English")
    ap.add_argument("--repo", help="local folder or GitHub URL to auto-detect from")
    ap.add_argument("--out", help="write the pipeline under this folder")
    args = ap.parse_args()
    env.load()
    print(vault.load_app_secrets())

    agent, last = Agent(args.repo), None
    if agent.detected:
        print("Detected:", agent.detected)
    message = args.prompt or input("Describe your pipeline> ")
    while True:
        r = agent.chat(message)
        show(r)
        last = r if "content" in r else last
        if args.prompt and args.out:
            break
        message = input("\nRefine / answer (blank to finish)> ").strip()
        if not message:
            break

    if not last or not last["valid"]:
        raise SystemExit("No valid pipeline generated.")
    if args.out:
        target = Path(args.out) / last["path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(last["content"])
        print("Written:", target)
    if args.repo and args.repo.startswith("https://") and not args.prompt:
        if input("Open a pull request? Type yes> ").strip() == "yes":
            print(open_pr(args.repo, last["path"], last["content"]))


if __name__ == "__main__":
    main()
