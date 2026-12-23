"""List API operations that no frontend source file calls.

"Wire every backend feature to a screen" (AGENTS.md): a new endpoint that no page
calls is unfinished. By default this is a report; `--check` makes it a gate against a ledger. It reads docs/api/openapi.json
and looks for each operation in frontend/src (tests excluded).

Matching rules (a text heuristic, so read the list as "probably unwired"):
- one operation = method + path; a call to GET never covers POST on the same path;
- a `{param}` segment matches `${...}` or a literal id, but never a segment that
  is itself a literal spec path (`/api/tax/lots/seed-from-activity` is not
  `/api/tax/lots/{lot_id}`);
- the reference must start and end at a string boundary, so `/health` is not found
  inside `/api/market/providers/health`;
- the method is read from `method: "X"` inside the same call's arguments (up to its
  closing bracket), GET when absent;
- health probes and inbound webhooks are listed apart: no page should call them.

    python scripts/report_endpoints_without_screen.py            # list (also dead client functions; quarterly review)
    python scripts/report_endpoints_without_screen.py --count    # screens missing, one number
    python scripts/report_endpoints_without_screen.py --check    # gate: ledger may only shrink
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = ROOT / "docs" / "api" / "openapi.json"
SRC = ROOT / "frontend" / "src"
METHODS = ("get", "post", "put", "patch", "delete")
LEDGER = Path(__file__).with_name("endpoints_without_screen_ledger.json")
NOT_A_SCREEN = ("/health", "/healthz", "/health/ready", "/api/telegram/webhook", "/api/errors/client")
_METHOD = re.compile(r"""method:\s*["'`](GET|POST|PUT|PATCH|DELETE)["'`]""", re.I)


def _frontend_text() -> str:
    parts = []
    for path in SRC.rglob("*"):
        if path.suffix in {".ts", ".tsx"} and ".test." not in path.name:
            parts.append(path.read_text(encoding="utf-8", errors="ignore"))
    return "\n".join(parts)


def _pattern(api_path: str) -> re.Pattern[str]:
    pieces = [re.escape(p) for p in re.split(r"\{[^}]+\}", api_path)]
    segment = r"(?:\$\{[^}]*\}|[\w.~-]+)"
    body = segment.join(pieces)
    # `/api/${source}/reconcile`: a template in the first segment covers every service.
    lead = re.match(r"/api/([\w-]+)/", api_path)
    if lead:
        head = re.escape(f"/api/{lead.group(1)}/")
        body = body.replace(head, r"/api/(?:" + re.escape(lead.group(1)) + r"|\$\{[^}]*\})/", 1)
    return re.compile(r"(?<![\w/.${}-])" + body + r"(?=[\"'`?#]|\$\{|$)", re.M)


def _own_arguments(text: str, start: int, limit: int = 600) -> str:
    """The rest of the call that holds the path: up to its closing bracket.

    A verb in the next call (`api(a); api(b, {method: "POST"})`) must not count.
    """
    depth = 0
    for i in range(start, min(len(text), start + limit)):
        ch = text[i]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
            if depth < 0:
                return text[start:i]
    return text[start: start + limit]


def called_methods(api_path: str, text: str, literal_paths: set[str]) -> set[str]:
    found: set[str] = set()
    for match in _pattern(api_path).finditer(text):
        if "{" in api_path and match.group(0) in literal_paths:
            continue
        m = _METHOD.search(_own_arguments(text, match.end()))
        found.add(m.group(1).lower() if m else "get")
    return found


def uncalled() -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    spec = json.loads(SPEC.read_text())
    text = _frontend_text()
    literal = {p for p in spec["paths"] if "{" not in p}
    screens: list[tuple[str, str]] = []
    infra: list[tuple[str, str]] = []
    for api_path, ops in sorted(spec["paths"].items()):
        called = called_methods(api_path, text, literal)
        for method in ops:
            if method in METHODS and method not in called:
                row = (method.upper(), api_path)
                (infra if api_path in NOT_A_SCREEN else screens).append(row)
    return screens, infra


_EXPORT = re.compile(r"^export (?:const|(?:async )?function) (\w+)", re.M)


def dead_clients(api_text: str, other_text: str) -> list[str]:
    """Functions of ``lib/api.ts`` that nothing uses: their endpoint looks wired but no page calls it."""
    return [
        name for name in _EXPORT.findall(api_text)
        if not re.search(rf"\b{name}\b", other_text) and len(re.findall(rf"\b{name}\b", api_text)) < 2
    ]


def _dead_clients_now() -> list[str]:
    api = SRC / "lib" / "api.ts"
    others = "\n".join(
        p.read_text(encoding="utf-8", errors="ignore") for p in SRC.rglob("*.ts*")
        if p != api and ".test." not in p.name
    )
    return dead_clients(api.read_text(encoding="utf-8"), others)


def check() -> int:
    """Gate: a new operation without a screen fails; a wired one must leave the ledger."""
    screens, _ = uncalled()
    now = {f"{m} {p}" for m, p in screens}
    ledger = set(json.loads(LEDGER.read_text()))
    new, wired = sorted(now - ledger), sorted(ledger - now)
    for op in new:
        print(f"NEW without a screen (wire it, or remove the endpoint): {op}")
    for op in wired:
        print(f"now wired, delete from {LEDGER.name}: {op}")
    if not (new or wired):
        print(f"ok: {len(now)} operations without a screen, none new")
    return 1 if (new or wired) else 0


if __name__ == "__main__":
    if "--check" in sys.argv:
        sys.exit(check())
    screens, infra = uncalled()
    if "--count" in sys.argv:
        print(len(screens))
    else:
        for method, path in screens:
            print(f"{method:6} {path}")
        print(f"\n{len(screens)} operations without a frontend caller")
        print(f"{len(infra)} more are probes or webhooks no page should call: "
              + ", ".join(f"{m} {p}" for m, p in infra))
        dead = _dead_clients_now()
        print(f"\n{len(dead)} client functions in lib/api.ts that no page uses" + (":" if dead else ""))
        for name in dead:
            print(f"  {name}")
