"""In-app updater: a request/status file handshake with the Proxmox host (ADR 0030).

The app never runs a deploy and holds no privilege. It writes one small request
file; a root timer on the host (``infra/scripts/updater-agent.sh``) reads it,
validates it against a fixed list of modes, runs ``quantfolio-update`` (after a
``--check`` preflight) and pushes a status file back. Nothing the browser sends
reaches a shell: the only input is a mode from ``MODES``.
"""

from __future__ import annotations

import json
import os
import re
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

# mode -> what the host agent runs. The agent keeps its own copy of this table.
MODES: dict[str, str] = {
    "check": "quantfolio-update --check",
    "update": "quantfolio-update",
    "update_llm": "quantfolio-update --with-llm",
}
STALE_RUNNING = timedelta(minutes=60)
STALE_REQUEST = timedelta(minutes=10)
STALE_PROGRESS = timedelta(minutes=30)
_ID = re.compile(r"^[0-9a-f]{32}$")


def updater_dir() -> Path:
    return Path(os.environ.get("QUANTFOLIO_UPDATER_DIR", "/var/lib/quantfolio/updater"))


def _now() -> datetime:
    return datetime.now(UTC)


def _read(path: Path) -> dict[str, Any] | None:
    try:
        if path.stat().st_size > 65536:
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _parse(ts: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(ts))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _progress(base: Path, status: dict[str, Any] | None) -> dict[str, Any] | None:
    """The step ``quantfolio-update`` is in (``update-stack.sh`` pushes it). Old runs are dropped."""
    data = _read(base / "progress.json")
    if not data or data.get("state") not in ("running", "ok", "failed"):
        return None
    updated = _parse(data.get("updated_at"))
    if not updated or _now() - updated > STALE_PROGRESS:
        return None
    if status and status.get("state") == "running":
        started = _parse(status.get("started_at"))
        if started and updated < started:
            return None
    return data


def current_state() -> dict[str, Any]:
    """What the screen shows: configured?, pending request, last status."""
    base = updater_dir()
    if not (base / "inbox").is_dir():
        return {"configured": False, "state": "not_installed", "busy": False, "status": None, "pending": None, "progress": None}
    pending = _read(base / "inbox" / "request.json")
    status = _read(base / "status.json")
    state = "idle"
    busy = False
    if pending:
        asked = _parse(pending.get("requested_at"))
        if asked and _now() - asked <= STALE_REQUEST:
            state, busy = "queued", True
    if status and status.get("state") == "running":
        started = _parse(status.get("started_at"))
        if started and _now() - started <= STALE_RUNNING:
            state, busy = "running", True
    elif status and not busy:
        state = str(status.get("state", "idle"))
    progress = _progress(base, status)
    if progress and progress["state"] == "running" and not busy:
        # A run started on the host console; a status written after the last step means it is over.
        ended = _parse(status.get("finished_at")) if status else None
        updated = _parse(progress.get("updated_at"))
        if not ended or (updated and updated > ended):
            state, busy = "running", True
    return {"configured": True, "state": state, "busy": busy, "status": status, "pending": pending, "progress": progress}


class UpdaterBusy(Exception):
    pass


class UpdaterNotInstalled(Exception):
    pass


def request_run(mode: str, user_id: str) -> dict[str, Any]:
    """Write the request file atomically. Raises on unknown mode, busy or missing host agent."""
    if mode not in MODES:
        raise ValueError("unknown mode")
    st = current_state()
    if not st["configured"]:
        raise UpdaterNotInstalled
    if st["busy"]:
        raise UpdaterBusy
    req = {"id": uuid.uuid4().hex, "mode": mode, "requested_at": _now().isoformat(), "requested_by": user_id}
    base = updater_dir()
    inbox = base / "inbox"  # the only app-writable place; status.json stays in the root-owned parent
    tmp = inbox / f".request.{req['id']}.tmp"
    tmp.write_text(json.dumps(req), encoding="utf-8")
    os.replace(tmp, inbox / "request.json")
    return req
