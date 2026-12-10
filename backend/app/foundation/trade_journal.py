"""The decision journal for real trades (roadmap F4).

Research behind the design (see the thread's note): the disposition effect is the best-documented retail bias, and a short
prompt reduced it in a controlled experiment but the effect had faded after three months (Huang and Guenther 2024), so the
journal is a standing habit, not a one-off warning; and what helps is a record made at the moment of the decision that is
scored against a plain benchmark afterwards. One line of why and an intended horizon is all it asks for.

A trade is a synced buy or sell. Its score is the instrument's return in EUR from the first close on or after the trade date
to the last close, against MSCI World (the book's benchmark) over the same dates. A way of looking back, not a verdict: a
few trades say little, and the score of a trade younger than its horizon is marked as still running.
"""
from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.foundation.eur_prices import benchmark_ticker, eur_closes
from app.foundation.live_positions import combined_positions
from app.foundation.models.entities import ActivityLedgerEntry, TradeJournalEntry

logger = logging.getLogger(__name__)

TRADE_TYPES = ("buy", "sell")
PENDING_DAYS = 30
MAX_ROWS = 40
MAX_WHY = 300
HORIZONS = (3, 6, 12, 24, 60)


def _window_returns(a: dict[str, float], b: dict[str, float], start: date) -> tuple[float, float] | None:
    """Both series' returns over one shared window: first and last date on or after ``start`` that
    both have. Returns None when that window has fewer than two dates, so no half-scored row shows."""
    days = sorted(d for d in a.keys() & b.keys() if d >= start.isoformat())
    if len(days) < 2:
        return None
    first, last = days[0], days[-1]
    if a[first] <= 0 or b[first] <= 0:
        return None
    return a[last] / a[first] - 1.0, b[last] / b[first] - 1.0


def set_note(db: Session, user_id: str, activity_id: str, why: str, horizon_months: int) -> TradeJournalEntry:
    """Create or replace the note of one of the user's own trades."""
    entry = db.query(ActivityLedgerEntry).filter(
        ActivityLedgerEntry.id == activity_id, ActivityLedgerEntry.user_id == user_id,
        ActivityLedgerEntry.activity_type.in_(TRADE_TYPES)).one_or_none()
    if entry is None:
        raise LookupError("no such trade")
    text = " ".join((why or "").split())[:MAX_WHY]
    if not text:
        raise ValueError("write one line of why")
    if horizon_months not in HORIZONS:
        raise ValueError(f"horizon must be one of {HORIZONS} months")
    row = db.query(TradeJournalEntry).filter(
        TradeJournalEntry.user_id == user_id, TradeJournalEntry.activity_id == activity_id).one_or_none()
    if row is None:
        row = TradeJournalEntry(user_id=user_id, activity_id=activity_id, why=text, horizon_months=horizon_months)
        db.add(row)
    else:
        row.why, row.horizon_months = text, horizon_months
    db.commit()
    return row


def journal(db: Session, user_id: str, *, today: date | None = None) -> dict[str, Any]:
    today = today or date.today()
    trades = (
        db.query(ActivityLedgerEntry)
        .filter(ActivityLedgerEntry.user_id == user_id, ActivityLedgerEntry.activity_type.in_(TRADE_TYPES))
        .order_by(ActivityLedgerEntry.date.desc(), ActivityLedgerEntry.created_at.desc())
        .limit(MAX_ROWS)
        .all()
    )
    notes = {n.activity_id: n for n in db.query(TradeJournalEntry).filter(TradeJournalEntry.user_id == user_id).all()}
    ticker_of = {p.isin.upper(): p.ticker for p in combined_positions(db, user_id, include_unreconciled=True) if p.ticker}
    cache: dict[str, dict[str, float]] = {}
    rate_cache: dict[str, dict[str, float] | None] = {}

    def closes(symbol: str) -> dict[str, float]:
        if symbol not in cache:
            cache[symbol] = eur_closes(db, symbol, days=1100, allow_live=False, rate_cache=rate_cache)
        return cache[symbol]

    bench = benchmark_ticker(db)
    rows: list[dict[str, Any]] = []
    pending = 0
    for t in trades:
        note = notes.get(t.id)
        if note is None and (today - t.date).days <= PENDING_DAYS:
            pending += 1
        if note is None and (today - t.date).days > 365:
            continue  # an old trade nobody wrote about stays out of the list
        row: dict[str, Any] = {
            "activity_id": t.id, "date": t.date.isoformat(), "side": t.activity_type, "name": t.description,
            "isin": t.isin, "symbol": t.symbol, "why": note.why if note else None,
            "horizon_months": note.horizon_months if note else None,
            "return_pct": None, "benchmark_pct": None, "excess_pct": None, "running": None,
        }
        if note is not None:
            symbol = ticker_of.get((t.isin or "").upper()) or t.symbol
            try:
                both = _window_returns(closes(symbol), closes(bench), t.date) if symbol else None
                r, b = both if both else (None, None)
            except Exception as exc:  # noqa: BLE001 - a price miss leaves the score empty, not the page
                logger.warning("trade journal: scoring %s failed: %s", t.id, exc)
                r = b = None
            if r is not None and b is not None:
                sign = -1.0 if t.activity_type == "sell" else 1.0  # selling is right when the sold line lagged
                row.update(return_pct=round(r * 100, 2), benchmark_pct=round(b * 100, 2),
                           excess_pct=round(sign * (r - b) * 100, 2))
            row["running"] = today < t.date + timedelta(days=round(note.horizon_months * 30.44))
        rows.append(row)
    return {"estimate": True, "benchmark": bench, "pending": pending, "horizons": list(HORIZONS), "entries": rows}
