"""What a deploy left behind: one short report of the first minutes after an update (roadmap I1).

Two recent deploys hit lock waits and idle sessions that only a prod session found. This reads the same facts the
Control Center does, plus the ones that matter right after a restart, and prints them as ``ok`` / ``WARN`` lines:

- the database is at the code's migration head;
- the worker is running, beat after the restart, and has its jobs registered;
- no database session sits idle in a transaction and no lock request is waiting (PostgreSQL only);
- no app error was first seen since the deploy started;
- the Control Center's error items.

    python -m app.foundation.deploy_report --since "2026-12-11T09:00:00+00:00"         # print
    python -m app.foundation.deploy_report --since ... --notify                       # also Telegram, one line

``update-app.sh`` runs it once after the health check and again 15 minutes later with ``--notify``.
"""
from __future__ import annotations

import argparse
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.foundation.models.entities import AppError

logger = logging.getLogger(__name__)

IDLE_TX_MINUTES = 5
WORKER_BEAT_MAX_AGE = timedelta(minutes=10)


def _check(name: str, ok: bool, detail: str) -> dict[str, Any]:
    return {"name": name, "ok": ok, "detail": detail}


def _parse(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def migration_check(db: Session) -> dict[str, Any]:
    from alembic.config import Config
    from alembic.runtime.migration import MigrationContext
    from alembic.script import ScriptDirectory

    try:
        from pathlib import Path

        root = Path(__file__).resolve().parents[2]
        script = ScriptDirectory.from_config(Config(str(root / "alembic.ini")))
        heads = set(script.get_heads())
        current = set(MigrationContext.configure(db.connection()).get_current_heads())
    except Exception as exc:  # noqa: BLE001 - a report must still print when one check cannot run
        return _check("migrations", False, f"could not compare: {type(exc).__name__}")
    return _check("migrations", heads == current, f"database at {', '.join(sorted(current)) or 'nothing'}"
                  + ("" if heads == current else f"; code expects {', '.join(sorted(heads))}"))


def worker_check(db: Session, now: datetime, since: datetime | None) -> dict[str, Any]:
    from app.foundation.control_center import worker_heartbeat

    beat = worker_heartbeat(db)
    if not beat:
        return _check("worker", False, "no heartbeat yet")
    beat_at, started = _parse(beat.get("beat_at")), _parse(beat.get("started_at"))
    if beat_at is None or now - beat_at > WORKER_BEAT_MAX_AGE:
        return _check("worker", False, f"last beat {beat.get('beat_at')}")
    if since is not None and started is not None and started < since:
        return _check("worker", False, "still the worker that started before this deploy; it was not restarted")
    return _check("worker", True, f"{len(beat.get('jobs', []))} jobs registered, started {beat.get('started_at')}")


def postgres_checks(db: Session) -> list[dict[str, Any]]:
    bind = db.get_bind()
    if bind is None or bind.dialect.name != "postgresql":
        return []
    idle = db.execute(text(
        "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND state = 'idle in transaction' "
        "AND now() - state_change > make_interval(mins => :m)"), {"m": IDLE_TX_MINUTES}).scalar() or 0
    waiting = db.execute(text("SELECT count(*) FROM pg_locks WHERE NOT granted")).scalar() or 0
    return [
        _check("idle sessions", idle == 0, f"{idle} idle in a transaction for over {IDLE_TX_MINUTES} minutes"),
        _check("lock waits", waiting == 0, f"{waiting} lock requests waiting"),
    ]


def error_check(db: Session, since: datetime | None, now: datetime) -> dict[str, Any]:
    start = since or now - timedelta(minutes=15)
    rows = db.query(AppError.kind, AppError.count).filter(AppError.first_seen >= start).all()
    return _check("new app errors", not rows, ", ".join(f"{k} x{n}" for k, n in rows[:5]) or "none since the deploy")


def attention_check(db: Session) -> dict[str, Any]:
    from app.foundation.control_center import attention_items

    errors = [i for i in attention_items(db) if i["severity"] == "error"]
    return _check("control center", not errors, "; ".join(i["title"] for i in errors[:4]) or "no error items")


def build_report(db: Session, *, since: datetime | None = None, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    checks = [migration_check(db), worker_check(db, now, since), *postgres_checks(db), error_check(db, since, now),
              attention_check(db)]
    return {"at": now.isoformat(), "ok": all(c["ok"] for c in checks), "checks": checks}


def format_report(report: dict[str, Any]) -> str:
    lines = [f"Deploy report {report['at']}: {'all fine' if report['ok'] else 'needs a look'}"]
    lines += [f"  {'ok  ' if c['ok'] else 'WARN'} {c['name']}: {c['detail']}" for c in report["checks"]]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Report what a deploy left behind.")
    parser.add_argument("--since", help="ISO time the deploy started (restart and error checks use it)")
    parser.add_argument("--notify", action="store_true", help="also send one Telegram line to the admins")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING)
    from app.foundation.core.db import SessionLocal

    since = _parse(args.since) if args.since else None
    with SessionLocal() as db:
        report = build_report(db, since=since)
        print(format_report(report))
        if args.notify:
            from app.foundation.notify import alert_owners

            bad = [f"{c['name']}: {c['detail']}" for c in report["checks"] if not c["ok"]]
            alert_owners(db, source="deploy", title="Deploy report",
                         telegram_text="Deploy check: all fine" if report["ok"] else "Deploy check, needs a look: " + "; ".join(bad),
                         body=format_report(report), severity="info" if report["ok"] else "warning", href="/settings/status")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
