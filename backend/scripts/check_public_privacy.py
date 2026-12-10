"""Privacy sweep for the public mirror (roadmap E3).

Fails when a tracked text file contains something that identifies the owner or
their setup: a personal e-mail address, a Windows/Linux home path, an IBKR paper
account id or a Telegram bot token. Personal patterns (your own names, hosts,
account ids) go in the git-ignored `backend/scripts/privacy_local_patterns.txt`,
one regex per line; the script reads it when present. Example/placeholder
values in tests and docs (RFC 5737/example.com style) are not flagged.

    python scripts/check_public_privacy.py
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

PATTERNS: dict[str, re.Pattern[str]] = {
    "personal e-mail": re.compile(
        r"[\w.+-]+@(?:icloud|gmail|googlemail|outlook|hotmail|gmx|web|yahoo|proton(?:mail)?)\.[a-z]{2,}", re.I
    ),
    "home path": re.compile(r"C:\\Users\\[^\\\s]+|/home/(?!user\b|runner\b|app\b)[a-z][\w-]*/", re.I),
    "IBKR account id": re.compile(r"\bDU[RK]?\d{6,8}\b"),
    "Telegram bot token": re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b"),
}
SKIP_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".ico", ".woff", ".woff2", ".pdf", ".lock", ".gz", ".zip"}
PLACEHOLDERS = ("DU1234567", "DU7654321", "DU0000000", "DU7777777")
SKIP_DIRS = ("docs/archive/", "docs/research/")
SKIP_NAMES = {"package-lock.json", "openapi.json", "check_public_privacy.py"}


def tracked_files() -> list[Path]:
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, check=True, capture_output=True, text=True).stdout
    return [ROOT / p for p in out.splitlines()]


def load_local_patterns() -> None:
    f = Path(__file__).with_name("privacy_local_patterns.txt")
    if f.is_file():
        for raw in f.read_text(encoding="utf-8").splitlines():
            if raw.strip() and not raw.startswith("#"):
                PATTERNS[f"local: {raw.strip()[:3]}…"] = re.compile(raw.strip(), re.I)


def main() -> int:
    load_local_patterns()
    hits: list[str] = []
    for path in tracked_files():
        if path.relative_to(ROOT).as_posix().startswith(SKIP_DIRS):
            continue
        if path.suffix.lower() in SKIP_SUFFIXES or path.name in SKIP_NAMES or not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for n, line in enumerate(text.splitlines(), 1):
            for label, pat in PATTERNS.items():
                m = pat.search(line)
                if m and m.group(0) not in PLACEHOLDERS:
                    hits.append(f"{path.relative_to(ROOT)}:{n}: {label}")
    for h in hits:
        print(h)
    if hits:
        print(f"{len(hits)} privacy finding(s)")
        return 1
    print("privacy sweep clean")
    return 0


if __name__ == "__main__":
    sys.exit(main())
