"""One calm Sunday message to Telegram (roadmap I3, with the alert budget N1).

The week in five lines: the book against the world index and the simple mix, what the alerts cost this week, the
dividends due soon, where each paper book stands, and what is due this month. It is a brief, not an alert: it carries
no price move, no call and no button, so it is one of the two planned pushes a week. It rides the desk's hourly reconcile job in the Sunday 18:00 Berlin
hour (the worker's thread pool allows no further job), straight after the desk's own weekly digest. Each section is optional; a part
that cannot be read is left out rather than guessed.
"""
from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Any

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

SOURCE = "sunday_brief"


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:+.1f} %"


def _eur(value: float) -> str:
    return f"{value:,.0f} EUR".replace(",", " ")


def _week_change(series: list[dict[str, Any]], key: str) -> float | None:
    """Change of *key* from the last point at least 7 days before the end to the end, or None."""
    if not series or series[-1].get(key) is None:
        return None  # the line must end on the same day as the book's
    points = [p for p in series if p.get(key) is not None]
    if len(points) < 2:
        return None
    end = date.fromisoformat(points[-1]["date"])
    base = next((p for p in reversed(points[:-1]) if date.fromisoformat(p["date"]) <= end - timedelta(days=7)), None)
    if base is None or not base[key]:
        return None
    return points[-1][key] / base[key] - 1.0


def book_line(perf: dict[str, Any]) -> str | None:
    if not perf.get("available"):
        return None
    series = perf["series"]
    book = _week_change(series, "unit_value")
    if book is None:
        return None
    world = _week_change(series, "benchmark")
    mix = _week_change(series, "simple_mix")
    parts = [f"Your book {_pct(book)} over 7 days"]
    if world is not None:
        parts.append(f"{perf.get('benchmark', 'world index')} {_pct(world)}")
    if mix is not None:
        parts.append(f"simple mix {_pct(mix)}")
    return ", ".join(parts) + "."


def paper_line(books: dict[str, Any]) -> str | None:
    rows = [b for b in books.get("books", []) if b.get("excess_pts") is not None and b.get("word") not in ("Too early", "No benchmark")]
    if not rows:
        return None
    ahead = sum(1 for b in rows if b["excess_pts"] >= 0)
    return f"Paper books: {ahead} of {len(rows)} ahead of MSCI World since their start."


def dividend_line(calendar: dict[str, Any]) -> str | None:
    total = calendar.get("upcoming_total_eur") or 0.0
    upcoming = calendar.get("upcoming") or []
    if not upcoming or total <= 0:
        return None
    return f"Dividends due in the next {calendar.get('horizon_days', 30)} days: about {_eur(total)} from {len(upcoming)} payments."


def build(db: Session, user_id: str) -> str:
    """The brief's text. Every source is read on its own so one failure drops only its line."""
    from app.decision.paper_books import books_overview
    from app.foundation import alert_budget
    from app.foundation.book_performance import compute_book_performance
    from app.foundation.dividend_calendar import dividend_calendar

    lines: list[str] = ["Your week"]
    readers: list[tuple[str, Any]] = [
        ("book", lambda: book_line(compute_book_performance(db, user_id))),
        ("paper", lambda: paper_line(books_overview(db, user_id))),
        ("dividends", lambda: dividend_line(dividend_calendar(db, user_id))),
    ]
    for name, read in readers:
        try:
            line = read()
        except (SQLAlchemyError, ArithmeticError, LookupError, TypeError, ValueError, OSError, RuntimeError) as exc:  # a missing section must not cancel the brief
            logger.warning("sunday brief: %s unreadable: %s", name, exc)
            db.rollback()
            continue
        if line:
            lines.append(line)
    week = alert_budget.weekly(db)
    lines.append(f"Alerts this week: {week['total']} of {week['budget']}.")
    lines.append("Nothing here needs a decision today. Open the app for the plan.")
    return "\n".join(lines)


def send(db: Session) -> dict[str, Any]:
    """Send the brief to the owner's linked chat; counted under ``sunday_brief`` in the alert budget."""
    from app.foundation import alert_budget, telegram_bot
    from app.foundation.models.entities import User

    owner = db.query(User).filter(User.role == "admin").order_by(User.created_at).first()
    if owner is None:
        return {"skipped": "no_admin"}
    account = telegram_bot.get_linked_account(db, owner.id)
    if account is None:
        return {"skipped": "no_chat"}
    sent = bool(telegram_bot.send_telegram_message(db, account.chat_id, build(db, owner.id), preview=False))
    if sent:
        alert_budget.record(db, SOURCE)
    return {"sent": sent}

