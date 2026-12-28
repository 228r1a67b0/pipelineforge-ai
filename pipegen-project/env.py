"""Load KEY=value lines from .env without overriding real environment variables."""
import os
from pathlib import Path


def load(path: str = ".env") -> None:
    f = Path(__file__).resolve().parent.parent / path
    if not f.is_file():
        return
    for line in f.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            if value.strip():
                os.environ.setdefault(key.strip(), value.strip().strip("'\""))
