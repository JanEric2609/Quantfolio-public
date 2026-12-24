"""Stock splits in the paper books.

A split leaves a holding's value unchanged: more shares, each worth less. The
stored price series is re-pulled split-adjusted within a day, but the shares a
paper book holds are its own record, so without this step a 10-for-1 split
reads as a 90 % loss, in the snapshots and in the evidence built on them.

Yahoo lists a spin-off as a split too, and adjusts the prices the same way.
Booking it like a split keeps the holding's value whole, as if the shares of
the new company had been put back into the old one.
"""
from __future__ import annotations

import logging
import math
from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.decision.paper_portfolio import _holdings_at_day_end, paper_close_eur
from app.foundation.models.entities import PaperCashFlow, PaperHolding, PaperPortfolio, PaperTrade
from app.foundation.models.entities._core import now_utc
from app.foundation.paper_cash import SPLIT_KIND, booked_splits, split_factor
from app.foundation.providers.utils import canonical_symbol

logger = logging.getLogger(__name__)

#: A smaller step than this cannot be told from an ordinary price move, and is worth less than one.
MIN_SPLIT_STEP = 0.03


def _new_events(events: Any, after: date, today: date, booked: set[date]) -> list[tuple[date, Decimal]]:
    """The splits that went ex after ``after`` and up to ``today``, oldest first, without those already booked."""
    out: list[tuple[date, Decimal]] = []
    for stamp, value in (events.items() if events is not None else ()):
        try:
            day = stamp.date() if hasattr(stamp, "date") else date.fromisoformat(str(stamp)[:10])
            factor = float(value)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(factor) or factor <= 0 or abs(factor - 1.0) < MIN_SPLIT_STEP:
            continue
        if after < day <= today and day not in booked:
            out.append((day, Decimal(str(round(factor, 8)))))
    return sorted(out)


def _reference_price(
    db: Session, holding: PaperHolding, before: date, booked: dict[str, list[tuple[date, Decimal]]],
) -> tuple[date, float] | None:
    """A day before ``before`` and the EUR price this holding was booked at then, per share as it counts them now.

    Its last buy, or the seed price: the cost of what was held before the first buy.
    """
    trades = db.query(PaperTrade).filter(
        PaperTrade.portfolio_id == holding.portfolio_id, PaperTrade.ticker == holding.ticker, PaperTrade.side == "buy")
    for trade in trades.order_by(PaperTrade.date.desc()).all():
        day = trade.date.date()
        if day < before and trade.price > 0:
            return day, float(trade.price / split_factor(booked, trade.ticker, day))
    then = next((h for h in _holdings_at_day_end(db, holding.portfolio_id, [holding], before - timedelta(days=1))
                 if h.id == holding.id), None)
    if then is None or not holding.created_at or not then.avg_buy_price or then.avg_buy_price <= 0:
        return None
    return holding.created_at.date(), float(then.avg_buy_price)


def _nearer_split(price: float, close: float, factor: float) -> bool:
    """Whether ``price`` is per old share when ``close`` is per new one: nearer ``factor`` times it than equal to it."""
    step = math.log(price / close)
    return abs(step - math.log(factor)) < abs(step)


def _prices_are_adjusted(db: Session, holding: PaperHolding, reference: tuple[date, float], factor: float) -> bool:
    """Whether the stored series already counts the split: that day's close is nearer price / factor than price.

    False while the series still waits for its re-pull, and for a split the prices never showed (a wrong event).
    """
    day, booked_price = reference
    close = paper_close_eur(db, holding.ticker or "", day)
    if close is None or not close.get("price"):
        return False
    return _nearer_split(booked_price, float(close["price"]), factor)


def _factor(events: list[tuple[date, Decimal]]) -> Decimal:
    out = Decimal(1)
    for _, per_old in events:
        out *= per_old
    return out


def _restate_trades_since(db: Session, holding: PaperHolding, events: list[tuple[date, Decimal]]) -> tuple[Decimal, Decimal]:
    """The net shares traded since the first ex-date: as the holding counts them now, and in today's shares.

    A trade on or after an ex-date is one in new shares, here and wherever a past day is rebuilt. One filled at the
    evening's close before the first trade of the ex-date was in old shares: it is restated, its value unchanged.
    """
    counted = todays = Decimal(0)
    trades = db.query(PaperTrade).filter(
        PaperTrade.portfolio_id == holding.portfolio_id, PaperTrade.ticker == holding.ticker,
        PaperTrade.date >= datetime.combine(events[0][0], time.min, tzinfo=UTC))
    for trade in trades.all():
        day, sign = trade.date.date(), 1 if trade.side == "buy" else -1
        counted += sign * trade.quantity
        missed, later = _factor([e for e in events if e[0] <= day]), _factor([e for e in events if e[0] > day])
        close = paper_close_eur(db, trade.ticker, day)
        if close and close.get("price") and trade.price > 0 and _nearer_split(
                float(trade.price), float(close["price"]) * float(later), float(missed)):
            trade.quantity, trade.price = trade.quantity * missed, trade.price / missed
            trade.avg_cost = trade.avg_cost / missed if trade.avg_cost is not None else None
        todays += sign * trade.quantity * later
    return counted, todays


def apply_splits(
    db: Session, portfolio_id: str, *, today: date | None = None, fetch: Callable[[str], Any] | None = None,
) -> list[dict[str, Any]]:
    """Restate each holding in today's shares for the splits since it was opened; each split counts once.

    The total cost stays, so the average cost falls by the same factor. Shares traded since the ex-date at the new
    price are new ones already and are not multiplied. A split is booked only once the stored
    prices show it, so that shares and prices always change together.
    """
    if fetch is None:
        from app.foundation.data_backbone.ingest import fetch_split_events as fetch
    today = today or now_utc().date()
    booked = booked_splits(db, portfolio_id)
    applied: list[dict[str, Any]] = []
    for holding in db.query(PaperHolding).filter(PaperHolding.portfolio_id == portfolio_id).all():
        opened: datetime | None = holding.created_at
        if not holding.ticker or opened is None or not holding.quantity or holding.quantity <= 0:
            continue
        ticker = holding.ticker.upper()
        done = {ex for ex, _ in booked.get(ticker, [])}
        events = _new_events(fetch(canonical_symbol(ticker)), opened.date(), today, done)
        if not events:
            continue
        reference = _reference_price(db, holding, events[0][0], booked)
        factor = _factor(events)
        if reference is None:
            continue
        if not _prices_are_adjusted(db, holding, reference, float(factor)):
            logger.info("paper split of %s (%s) not booked yet: the stored prices do not show it", ticker, factor)
            continue
        cost = holding.quantity * holding.avg_buy_price
        traded, traded_today = _restate_trades_since(db, holding, events)
        shares = holding.quantity - traded  # held into the first ex-date
        for ex, per_old in events:
            db.add(PaperCashFlow(
                portfolio_id=portfolio_id, date=ex, kind=SPLIT_KIND, ticker=ticker, quantity=shares,
                amount_per_unit=per_old, currency="EUR", amount_eur=Decimal("0"),
            ))
            shares *= per_old
            applied.append({"ticker": ticker, "ex_date": ex.isoformat(), "factor": float(per_old)})
        holding.quantity = shares + traded_today
        holding.avg_buy_price = cost / holding.quantity
        logger.info("paper book %s: %s restated for a split of %s", portfolio_id, ticker, factor)
    if applied:
        db.commit()
    return applied


def apply_splits_everywhere(db: Session, *, fetch: Callable[[str], Any] | None = None) -> dict[str, Any]:
    """:func:`apply_splits` for every paper book, asking for each instrument's splits once."""
    if fetch is None:
        from app.foundation.data_backbone.ingest import fetch_split_events as fetch
    ask = fetch
    seen: dict[str, Any] = {}

    def once(symbol: str) -> Any:
        if symbol not in seen:
            seen[symbol] = ask(symbol)
        return seen[symbol]

    applied: list[dict[str, Any]] = []
    for (portfolio_id,) in db.query(PaperPortfolio.id).all():
        applied += apply_splits(db, portfolio_id, fetch=once)
    return {"asked": len(seen), "applied": applied}
