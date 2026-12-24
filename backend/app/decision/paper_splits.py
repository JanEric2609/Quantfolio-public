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
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.decision.paper_portfolio import paper_close_eur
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


def _reference_price(db: Session, holding: PaperHolding, before: date) -> tuple[date, float] | None:
    """A day and the EUR price this holding was booked at then, before ``before``: its last buy, or the seed price."""
    buy = (
        db.query(PaperTrade)
        .filter(PaperTrade.portfolio_id == holding.portfolio_id, PaperTrade.ticker == holding.ticker,
                PaperTrade.side == "buy")
        .order_by(PaperTrade.date.desc())
        .all()
    )
    for trade in buy:
        if trade.date.date() < before and trade.price > 0:
            return trade.date.date(), float(trade.price)
    if buy or not holding.created_at or not holding.avg_buy_price or holding.avg_buy_price <= 0:
        return None
    return holding.created_at.date(), float(holding.avg_buy_price)


def _prices_are_adjusted(db: Session, holding: PaperHolding, reference: tuple[date, float], factor: float) -> bool:
    """Whether the stored series already counts the split: that day's close is nearer price / factor than price.

    False while the series still waits for its re-pull, and for a split the prices never showed (a wrong event).
    """
    day, booked_price = reference
    close = paper_close_eur(db, holding.ticker or "", day)
    if close is None or not close.get("price"):
        return False
    step = math.log(booked_price / float(close["price"]))
    return abs(step - math.log(factor)) < abs(step)


def apply_splits(
    db: Session, portfolio_id: str, *, today: date | None = None, fetch: Callable[[str], Any] | None = None,
) -> list[dict[str, Any]]:
    """Restate each holding in today's shares for the splits since it was opened; each split counts once.

    The total cost stays, so the average cost falls by the same factor. A split is booked only once the stored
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
        reference = _reference_price(db, holding, events[0][0])
        factor = Decimal(1)
        for _, per_old in events:
            factor *= per_old
        if reference is None:
            continue
        day, price = reference
        # Splits booked since that day are in the stored prices already.
        reference = (day, price / float(split_factor(booked, ticker, day)))
        if not _prices_are_adjusted(db, holding, reference, float(factor)):
            logger.info("paper split of %s (%s) not booked yet: the stored prices do not show it", ticker, factor)
            continue
        for ex, per_old in events:
            db.add(PaperCashFlow(
                portfolio_id=portfolio_id, date=ex, kind=SPLIT_KIND, ticker=ticker, quantity=holding.quantity,
                amount_per_unit=per_old, currency="EUR", amount_eur=Decimal("0"),
            ))
            holding.quantity = holding.quantity * per_old
            holding.avg_buy_price = holding.avg_buy_price / per_old
            applied.append({"ticker": ticker, "ex_date": ex.isoformat(), "factor": float(per_old)})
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
