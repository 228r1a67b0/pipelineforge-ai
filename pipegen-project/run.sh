#!/usr/bin/env bash
# One command to set up and start PipeGen on Ubuntu.
set -e
cd "$(dirname "$0")"
if ! dpkg -s python3-venv >/dev/null 2>&1; then
  sudo apt-get update && sudo apt-get install -y python3-venv
fi
[ -f .venv/bin/activate ] || python3 -m venv .venv
. .venv/bin/activate
pip install -q -r requirements.txt
python -m pytest -q
python app.py
