"""How much the system pushes to Telegram, counted per week against a budget (roadmap N1).

Why: studies of trading apps (summarised in the IOSCO digital-engagement report, 2025) found that push notifications
raise trading and risk-taking, for example +11 % trades in an FCA trial and 25 % more trading within 15 minutes of a
+-5 % move alert. The policy here: a push is for something that needs a decision (a plan action due, a crash-guard
level, a held name's rated 8-K or news, a desk stop), never for a plain price move, and the week's total stays
visible. Interactive replies (a reply to /balance, an expense logged) are not alerts and are not counted.

Counting only: nothing is blocked when the budget is passed; the Control Center says so and the owner decides.
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.foundation.models.entities import AlertLog
from app.foundation.settings import get_public_settings

logger = logging.getLogger(__name__)

DEFAULT_WEEKLY_BUDGET = 25


def record(db: Session, source: str) -> None:
    """Note that one alert from ``source`` reached the chat. Never raises: counting must not break an alert."""
    try:
        db.add(AlertLog(source=source[:32]))
        db.commit()
    except Exception as exc:  # noqa: BLE001 - a counting miss is logged and dropped
        db.rollback()
        logger.warning("alert budget: could not record %s: %s", source, exc)


def _week_start(now: datetime) -> datetime:
    start = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    return start


def weekly(db: Session, *, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    start = _week_start(now)
    rows = (
        db.query(AlertLog.source, func.count(AlertLog.id))
        .filter(AlertLog.created_at >= start)
        .group_by(AlertLog.source)
        .all()
    )
    by_source = {str(src): int(n) for src, n in rows}
    try:
        budget = int(get_public_settings(db).get("alert_weekly_budget") or DEFAULT_WEEKLY_BUDGET)
    except (TypeError, ValueError):
        budget = DEFAULT_WEEKLY_BUDGET
    total = sum(by_source.values())
    return {"week_start": start.date().isoformat(), "total": total, "budget": budget,
            "over_budget": total > budget, "by_source": dict(sorted(by_source.items(), key=lambda kv: -kv[1]))}
