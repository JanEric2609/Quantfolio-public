"""What dividends your holdings are likely to pay next, and what they paid in the last twelve months (roadmap F3).

Method (the same one Getquin uses for its forecast, see the thread's research note): a dividend a provider has already
listed with a future ex-date is **announced**; otherwise last year's payout is carried forward a year at the same
per-share amount, **expected**. Amounts are per-share in the listing's currency, restated in EUR at today's rate and
multiplied by the quantity held today. Accumulating funds pay nothing out, so they never appear. Received dividends come
from the tax ledger, which both brokers' syncs fill, so the figure matches what the tax cockpit knows.

An estimate: a company can cut, skip or move a dividend, and a position bought or sold since last year changes the sum.
"""
from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.foundation import market
from app.foundation.eur_prices import eur_price
from app.foundation.live_positions import combined_positions, live_positions, manual_holdings_filter, split_bank_twins
from app.foundation.models.entities import Holding, Portfolio, TaxLedgerEvent

logger = logging.getLogger(__name__)

HORIZON_DAYS = 120
CHART_DAYS = 365
READ_BUDGET_S = 25.0  # all provider reads of one request together; the rest are reported as unreadable
READ_WORKERS = 6  # provider reads at a time; more risks Yahoo throttling the whole app
_CACHE_TTL_S = 6 * 3600
_cache: dict[str, tuple[float, list[dict[str, Any]]]] = {}


def clear_cache() -> None:
    _cache.clear()


def _histories(db: Session, tickers: list[str], start: date) -> dict[str, list[dict[str, Any]] | None]:
    """Each ticker's dividend history, or None when it could not be read (never cached: a blip must not hide payers).

    Read side by side, :data:`READ_WORKERS` at a time: one after the other, a book of 25 positions kept Home waiting
    for 25 provider calls. All reads together get :data:`READ_BUDGET_S`; what has not answered by then is reported
    as unreadable.
    """
    now = time.monotonic()
    out: dict[str, list[dict[str, Any]] | None] = {}
    missing: list[str] = []
    for ticker in tickers:
        hit = _cache.get(ticker)
        if hit and now - hit[0] < _CACHE_TTL_S:
            out[ticker] = hit[1]
        else:
            out[ticker] = None
            missing.append(ticker)
    if not missing:
        return out
    # Built here: the worker threads must not touch the request's database session.
    try:
        registry = market.build_provider_registry(db)
    except Exception as exc:  # noqa: BLE001 - a settings or secret read error leaves them unreadable, not a 500
        logger.warning("dividend calendar: no provider registry: %s", exc)
        return out

    def read(ticker: str) -> list[dict[str, Any]]:
        rows = market.dividend_history(db, ticker, start, strict=True, registry=registry)
        _cache[ticker] = (time.monotonic(), rows)  # kept even when it answers after the budget is spent
        return rows

    pool = ThreadPoolExecutor(max_workers=READ_WORKERS, thread_name_prefix="dividends")
    try:
        futures = {pool.submit(read, ticker): ticker for ticker in missing}
        done, late = wait(futures, timeout=READ_BUDGET_S)
        for future in done:
            try:
                out[futures[future]] = future.result()
            except Exception as exc:  # noqa: BLE001 - one provider miss must not hide the other positions
                logger.warning("dividend calendar: history for %s failed: %s", futures[future], exc)
        if late:
            logger.warning("dividend calendar: %d histories not read within %.0f s", len(late), READ_BUDGET_S)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return out


def _day(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def upcoming_for(history: list[dict[str, Any]], today: date, horizon_days: int = HORIZON_DAYS) -> list[tuple[date, float, str]]:
    """``[(ex_date, amount per share, "announced" | "expected")]`` inside the horizon, soonest first."""
    end = today + timedelta(days=horizon_days)
    announced: list[tuple[date, float, str]] = []
    past: list[tuple[date, float]] = []
    for row in history:
        ex, amount = _day(row.get("ex_date")), row.get("amount")
        if ex is None or not amount or float(amount) <= 0:
            continue
        if ex >= today:
            if ex <= end:
                announced.append((ex, float(amount), "announced"))
        else:
            past.append((ex, float(amount)))
    out = list(announced)
    for ex, amount in past:
        nxt = ex + timedelta(days=365)
        if not today <= nxt <= end:
            continue
        # An announced payout near the same date replaces the projection of last year's.
        if any(abs((a[0] - nxt).days) <= 30 for a in announced):
            continue
        out.append((nxt, amount, "expected"))
    return sorted(out)


def received_last_12m(db: Session, user_id: str, today: date) -> float:
    rows = (
        db.query(TaxLedgerEvent.gross_eur)
        .filter(TaxLedgerEvent.user_id == user_id, TaxLedgerEvent.event_type == "dividend",
                TaxLedgerEvent.event_date > today - timedelta(days=365), TaxLedgerEvent.event_date <= today)
        .all()
    )
    return float(sum((Decimal(r[0] or 0) for r in rows), Decimal(0)))


@dataclass(frozen=True)
class _Held:
    ticker: str
    name: str
    quantity: Decimal


def _held(db: Session, user_id: str) -> list[_Held]:
    """Synced positions plus holdings typed in by hand (not the mirrored copies), one line per ticker."""
    manual = (
        db.query(Holding)
        .join(Portfolio, Holding.portfolio_id == Portfolio.id)
        .filter(Portfolio.user_id == user_id, manual_holdings_filter())
        .all()
    )
    manual, twins = split_bank_twins(db, user_id, manual)
    typed = {h.isin: h.ticker for h in twins if h.isin and h.ticker}
    lines = [(p.ticker or typed.get(p.isin), p.name, p.quantity) for p in combined_positions(db, user_id)]
    # A holding typed in with an ISIN only stands in for its synced twin (left out
    # above until reviewed), so it takes that position's listing.
    listings = {p.isin: p.ticker for p in live_positions(db, user_id, include_unreconciled=True) if p.isin and p.ticker}
    lines += [(h.ticker or listings.get(h.isin or ""), h.name, Decimal(h.quantity or 0)) for h in manual]
    out: dict[str, _Held] = {}
    for ticker, name, quantity in lines:
        if not ticker or quantity <= 0:
            continue
        held = out.get(ticker.upper())
        out[ticker.upper()] = _Held(ticker, held.name, held.quantity + quantity) if held else _Held(ticker, name, quantity)
    return list(out.values())


def dividend_calendar(
    db: Session, user_id: str, *, today: date | None = None, by_calendar_year: bool = False,
) -> dict[str, Any]:
    today = today or date.today()
    items: list[dict[str, Any]] = []
    unreadable: list[str] = []
    held = _held(db, user_id)
    # Back to 1 January of last year: the family tax estimate needs that whole year.
    histories = _histories(db, [p.ticker for p in held], min(today - timedelta(days=400), date(today.year - 1, 1, 1)))
    by_year: dict[str, dict[str, float]] = {}
    for p in held:
        history = histories[p.ticker]
        if history is None:
            unreadable.append(p.ticker)
            continue
        if by_calendar_year:
            paid = by_year.setdefault(p.ticker, {"this": 0.0, "last": 0.0})
            past = [(_day(r.get("ex_date")), float(r.get("amount") or 0)) for r in history]
            coming = [(ex, amount) for ex, amount, _ in upcoming_for(history, today, CHART_DAYS)]
            for ex, per_share in [*((e, a) for e, a in past if e and e < today), *coming]:
                if ex is None or per_share <= 0 or ex.year not in (today.year - 1, today.year):
                    continue
                per_share_eur = eur_price(db, p.ticker, per_share, on=min(ex, today).isoformat())
                if per_share_eur is not None:
                    paid["this" if ex.year == today.year else "last"] += per_share_eur * float(p.quantity)
        for ex, per_share, status in upcoming_for(history, today, CHART_DAYS):
            per_share_eur = eur_price(db, p.ticker, per_share, on=today.isoformat())
            items.append({
                "ticker": p.ticker, "name": p.name, "ex_date": ex.isoformat(), "status": status,
                "per_share": round(per_share, 4), "quantity": float(p.quantity),
                "amount_eur": round(per_share_eur * float(p.quantity), 2) if per_share_eur is not None else None,
            })
    items.sort(key=lambda i: i["ex_date"])
    soon_end = (today + timedelta(days=HORIZON_DAYS)).isoformat()
    soon = [i for i in items if i["ex_date"] <= soon_end]
    months: dict[str, dict[str, float]] = {}
    for i in items:
        m = months.setdefault(i["ex_date"][:7], {"announced_eur": 0.0, "expected_eur": 0.0})
        m[f"{i['status']}_eur"] += i["amount_eur"] or 0.0
    return {
        "estimate": True, "not_tax_advice": True, "currency": "EUR", "horizon_days": HORIZON_DAYS,
        "received_12m_eur": round(received_last_12m(db, user_id, today), 2),
        "upcoming": soon,
        "upcoming_total_eur": round(sum(i["amount_eur"] or 0.0 for i in soon), 2),
        "next_12m_total_eur": round(sum(i["amount_eur"] or 0.0 for i in items), 2),
        "next": soon[0] if soon else None,
        "monthly": [{"month": k, "announced_eur": round(v["announced_eur"], 2), "expected_eur": round(v["expected_eur"], 2)}
                    for k, v in sorted(months.items())],
        "unreadable": unreadable,
        # What each holding pays out this calendar year and paid last year, at today's quantity.
        **({"by_year": by_year} if by_calendar_year else {}),
    }
