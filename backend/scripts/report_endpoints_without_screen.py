"""List API operations that no frontend source file references.

"Wire every backend feature to a screen" (AGENTS.md): a new endpoint that no page
calls is unfinished. This is a report, not a gate: it reads docs/api/openapi.json
and greps frontend/src for each path (path parameters match any `${...}` segment).

    python scripts/report_endpoints_without_screen.py            # list
    python scripts/report_endpoints_without_screen.py --count    # one number
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = ROOT / "docs" / "api" / "openapi.json"
SRC = ROOT / "frontend" / "src"


def _frontend_text() -> str:
    parts = []
    for path in SRC.rglob("*"):
        if path.suffix in {".ts", ".tsx"} and ".test." not in path.name:
            parts.append(path.read_text(encoding="utf-8", errors="ignore"))
    return "\n".join(parts)


def _pattern(api_path: str) -> re.Pattern[str]:
    # /api/x/{id}/y -> /api/x/<anything without a slash>/y ; a prefix of the call
    # (query string follows) is fine, so no end anchor.
    pieces = re.split(r"\{[^}]+\}", api_path)
    return re.compile(r"[^/\s'\"`]+".join(re.escape(p) for p in pieces))


def uncalled() -> list[tuple[str, str]]:
    spec = json.loads(SPEC.read_text())
    text = _frontend_text()
    out: list[tuple[str, str]] = []
    for api_path, ops in sorted(spec["paths"].items()):
        if _pattern(api_path).search(text):
            continue
        for method in ops:
            if method in {"get", "post", "put", "patch", "delete"}:
                out.append((method.upper(), api_path))
    return out


if __name__ == "__main__":
    rows = uncalled()
    if "--count" in sys.argv:
        print(len(rows))
    else:
        for method, path in rows:
            print(f"{method:6} {path}")
        print(f"\n{len(rows)} operations without a frontend caller")
