"""Scan repository files for accidentally committed live secrets or private keys."""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

PATTERNS = [
    ("AWS Access Key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("Private Key PEM", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("GitHub Token", re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{20,}\b")),
    ("OpenAI/Anthropic/Google Live Key", re.compile(r"\b(?:sk-proj-|sk-ant-|AIza[0-9A-Za-z_-]{35})\b")),
]

IGNORE_DIRS = {".venv", "node_modules", ".git", ".pytest_cache", ".pytest_tmp", "dist", "__pycache__"}


def scan_repo() -> list[str]:
    findings: list[str] = []
    for path in ROOT.rglob("*"):
        if path.is_dir():
            continue
        if any(part in IGNORE_DIRS for part in path.parts):
            continue
        if path.suffix in {".db", ".sqlite", ".png", ".jpg", ".ico", ".woff2"}:
            continue
        try:
            content = path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for label, regex in PATTERNS:
            if regex.search(content):
                findings.append(f"{label} found in {path.relative_to(ROOT)}")
    return findings


if __name__ == "__main__":
    hits = scan_repo()
    if hits:
        print("SECRET SCAN FAILED:")
        for h in hits:
            print(" -", h)
        sys.exit(1)
    print("Secret scan clean: 0 exposed live secrets detected.")
