"""The strong-day cell (ADR 0028 amendment 2026-12-01): follow a strong, confirmed US index day, long or short.

Paper only. The rule is the one ``scripts/strong_day_replay.py`` replayed, read on 30-minute SPY and QQQ bars:

* sigma = std of the previous 20 sessions' close-to-close log returns (the 15:30 bar's close is the session close);
* r = close of the 10:00 bar (10:30 New York) over the previous close, minus one;
* strong: ``|r| >= min_move_sigmas * sigma``; confirmed: the 10:30 bar (closes 11:00) is still at least
  ``hold_fraction`` of the move in the same direction;
* entry between 11:01 and 11:30 New York at the live reference price, in the direction of r; one entry per
  index per day.

Exits are on price (``events._strong_exit``): the initial stop is ``stop_sigma`` x sigma of the entry, a trailing stop
follows once the trade is one stop distance in profit, and the position is flat at 15:57 New York. The replay checked
stops on 30-minute closes only; the live desk checks them on each monitor tick, so fills differ.
"""
from __future__ import annotations

import logging
import math
import statistics
from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy.orm import Session

from app.foundation import technical
from app.foundation.models.entities import DeskPosition
from app.foundation.providers.alpaca_provider import DataUnavailable

from . import calendar as cal
from . import cfd_instruments as ci
from . import event_sizing, news
from .prereg_events import EVENT_HASH
from .event_sources import Candidate

logger = logging.getLogger(__name__)
NY = ZoneInfo("America/New_York")
RULES = technical.EVENT_RULES["strong_day"]
CELL = "strong_day:cfd"
T_OPEN, T_DECIDE, T_CONFIRM, T_LAST = time(9, 30), time(10, 0), time(10, 30), time(15, 30)
ENTER_FROM, ENTER_TO, FLAT_AT = time(11, 1), time(11, 30), time(15, 57)


def _sessions(bars: list[dict[str, Any]]) -> dict[date, dict[time, float]]:
    by_day: dict[date, dict[time, float]] = defaultdict(dict)
    for b in bars:
        t = b["t"].astimezone(NY)
        if T_OPEN <= t.time() <= T_LAST and b.get("c"):
            by_day[t.date()][t.time()] = float(b["c"])
    return by_day


def read_day(bars: list[dict[str, Any]], today: date) -> dict[str, Any] | None:
    """The strong-day reading for *today* from 30-minute bars ``{"t": bar start, "c": close}``, or ``None`` when the
    day is not strong, not (yet) confirmed, or the history is too short. Mirrors ``scripts/strong_day_replay.py``."""
    by_day = _sessions(bars)
    today_bars = by_day.get(today)
    if not today_bars or any(k not in today_bars for k in (T_OPEN, T_DECIDE, T_CONFIRM)):
        return None
    closes = [by_day[d][T_LAST] for d in sorted(by_day) if d < today and T_LAST in by_day[d]]
    n = RULES["sigma_days"]
    if len(closes) < n + 1:
        return None
    rets = [math.log(closes[j] / closes[j - 1]) for j in range(len(closes) - n, len(closes))]
    sigma = statistics.stdev(rets)
    prev = closes[-1]
    if sigma <= 0 or prev <= 0:
        return None
    r = today_bars[T_DECIDE] / prev - 1
    if r == 0 or abs(r) < RULES["min_move_sigmas"] * sigma:
        return None
    sign = 1 if r > 0 else -1
    held = sign * (today_bars[T_CONFIRM] / prev - 1)
    if held < RULES["hold_fraction"] * abs(r):
        return None
    return {"sign": sign, "r": r, "sigma": sigma, "prev_close": prev, "held": held}


def in_entry_window(now: datetime) -> bool:
    local = now.astimezone(NY)
    return (local.weekday() <= 4 and cal.is_trading_day(local.date(), "XNYS")
            and not cal.is_early_close(local.date(), "XNYS") and ENTER_FROM <= local.time() <= ENTER_TO)


def flat_at(now: datetime) -> datetime:
    local = now.astimezone(NY)
    return datetime.combine(local.date(), FLAT_AT, tzinfo=NY).astimezone(UTC)


def prepare(db: Session, provider: Any, cli: Any, now: datetime, errors: list[str] | None = None) -> list[Candidate]:
    """Candidates for the two US index CFDs. *provider* is the Alpaca data provider (``None`` = no key: nothing)."""
    if provider is None or not in_entry_window(now):
        return []
    today = now.astimezone(NY).date()
    day_start = datetime.combine(today, time(0), tzinfo=NY).astimezone(UTC)
    out: list[Candidate] = []
    for inst in ci.INDICES:
        if inst.key not in RULES["instruments"] or not inst.underlying.alpaca_symbol:
            continue
        taken = db.query(DeskPosition).filter(DeskPosition.cell == CELL, DeskPosition.created_at >= day_start).all()
        if any(p.underlying_isin == inst.underlying.isin for p in taken):
            continue
        try:
            bars = provider.get_intraday_bars(inst.underlying.alpaca_symbol, "30Min", now - timedelta(days=45), now)
            reading = read_day(bars, today)
            if reading is None:
                continue
            ref = ci.reference_price(db, cli, inst, now, errors)
            daily = ci.daily_bars(db, inst, days=10)
        except (DataUnavailable, ValueError, KeyError, TypeError, ArithmeticError, httpx.HTTPError) as exc:
            logger.info("desk strong day read failed: %s", type(exc).__name__)
            if errors is not None:
                errors.append(f"strong_day:{inst.key}")
            continue
        if ref is None or not daily:
            continue
        level = Decimal(str(daily[-1].close))
        stop = Decimal(str(round(RULES["stop_sigma"] * reading["sigma"], 6))) * Decimal(ref)  # index points, off the entry price
        sign = reading["sign"]
        move = reading["r"]
        sigmas = abs(move) / reading["sigma"]
        out.append(Candidate(
            cell=CELL, inst=inst, direction="long" if sign > 0 else "short", ref_price=ref, stop_distance=stop,
            max_exit_at=flat_at(now),
            reason=(f"strong day. {inst.key} was {move:+.1%} at 10:30 New York ({sigmas:.1f} sigma) and held it at 11:00; "
                    f"following it with a stop and a trailing stop, flat at 15:57."),
            evidence={"move": round(move, 4), "sigmas": round(sigmas, 2), "sigma": round(reading["sigma"], 5),
                      "held": round(reading["held"], 4)},
            level=level))
    return out


#: Session closes already read, by (symbol, New York date). A past session's close does not change.
_CLOSES: dict[tuple[str, date], Decimal] = {}
#: Failed reads, by the same key: not asked again for an hour, as the Signals page polls every minute.
_MISSES: dict[tuple[str, date], datetime] = {}
MISS_TTL = timedelta(hours=1)


def _session_close(provider: Any, symbol: str, day: date, now: datetime) -> Decimal | None:
    if (symbol, day) not in _CLOSES:
        missed = _MISSES.get((symbol, day))
        if missed is not None and now - missed < MISS_TTL:
            return None
        start = datetime.combine(day, T_OPEN, tzinfo=NY).astimezone(UTC)
        end = datetime.combine(day, time(16, 0), tzinfo=NY).astimezone(UTC)
        try:
            bars = provider.get_intraday_bars(symbol, "30Min", start, end)
            close = _sessions(bars).get(day, {}).get(T_LAST)
        except (DataUnavailable, ValueError, KeyError, TypeError, ArithmeticError, httpx.HTTPError) as exc:
            logger.info("desk strong day baseline read failed: %s", type(exc).__name__)
            _MISSES[(symbol, day)] = now
            return None
        if close is None:
            _MISSES[(symbol, day)] = now
            return None
        _CLOSES[(symbol, day)] = Decimal(str(close))
    return _CLOSES[(symbol, day)]


def plain_baseline(db: Session, now: datetime) -> dict[str, Any]:
    """The plain "follow the first 1.5 hours" rule on the days the cell traded, beside the cell's own result.

    Same days, entry price, size, spread and FX fee; the direction is the first 1.5 hours' move by construction
    (the cell only enters a move that held). The one difference: no stop and no trailing stop, out at the close.
    So it measures what the cell's exits add. A measurement only; a trade whose close cannot be read is left out."""
    # The trades the cell's scorecard counts: paper, under the current registration.
    rows = db.query(DeskPosition).filter(DeskPosition.cell == CELL, DeskPosition.status == "closed",
                                         DeskPosition.net_eur.isnot(None), DeskPosition.mode == "paper",
                                         DeskPosition.prereg_hash == EVENT_HASH).all()
    out: dict[str, Any] = {"n": 0, "n_closed": len(rows), "rule_mean_eur": None, "plain_mean_eur": None}
    provider = news.alpaca_for(db) if rows else None
    if provider is None:
        return out
    today = now.astimezone(NY).date()
    rule: list[Decimal] = []
    plain: list[Decimal] = []
    for p in rows:
        inst = ci.for_symbol(db, p.underlying_isin)
        entry, qty = Decimal(p.entry_price or 0), Decimal(p.quantity or 0)
        if inst is None or not inst.underlying.alpaca_symbol or entry <= 0 or p.entry_at is None:
            continue
        day = (p.entry_at if p.entry_at.tzinfo else p.entry_at.replace(tzinfo=UTC)).astimezone(NY).date()
        if day > today or (day == today and now.astimezone(NY).time() < time(16, 0)):
            continue
        close = _session_close(provider, inst.underlying.alpaca_symbol, day, now)
        if close is None:
            continue
        gross = (close / entry - 1) * (1 if p.direction == "long" else -1) * entry * qty
        fx_fee = abs(gross) * event_sizing.FX_FEE if inst.usd else Decimal(0)
        plain.append(gross - Decimal(p.spread_pct or 0) * entry * qty - fx_fee)
        rule.append(Decimal(p.net_eur or 0))  # filtered to non-null above
    if plain:
        out.update(n=len(plain), rule_mean_eur=float(sum(rule) / len(rule)), plain_mean_eur=float(sum(plain) / len(plain)))
    return out
