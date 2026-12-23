"""Simple portfolios anyone could hold instead (roadmap L-P1): a fixed UCITS mix and a calmer version of it.

A third each in world shares, global bonds (euro hedged) and physical gold, rebalanced daily, in euros. The calmer
version holds only as much of that mix as keeps its recent volatility near ``TARGET_VOL``; the rest is cash earning
nothing, and it never borrows. No costs or taxes: a yardstick, not a plan.
"""
from __future__ import annotations

import math
from bisect import bisect_right
from datetime import date
from typing import Any

import numpy as np
from sqlalchemy.orm import Session

#: iShares Core MSCI World, Core Global Aggregate Bond (EUR hedged) and Physical Gold, all on Xetra.
UCITS_MIX = ("EUNL.DE", "EUNA.DE", "PPFB.DE")
TARGET_VOL = 0.06
VOL_WINDOW = 60
MAX_CARRY_DAYS = 5
_TRADING_DAYS = 252


def _at(days: list[str], values: list[float], day: str) -> float | None:
    i = bisect_right(days, day) - 1
    if i < 0 or (date.fromisoformat(day) - date.fromisoformat(days[i])).days > MAX_CARRY_DAYS:
        return None
    return values[i]


def mix_levels(closes: list[dict[str, float]]) -> tuple[list[str], list[float], list[float]]:
    """(days, mix level, calmer level) on the days every asset has a close; both start at 100.

    The calmer version's share for a day is set from the mix's volatility up to the day before.
    """
    if not closes or any(not c for c in closes):
        return [], [], []
    days = sorted(set.intersection(*(set(c) for c in closes)))
    if len(days) < 2:
        return [], [], []
    prices = np.array([[c[d] for c in closes] for d in days], dtype=float)
    returns = (prices[1:] / prices[:-1] - 1.0).mean(axis=1)
    mix, calm = [100.0], [100.0]
    for t, r in enumerate(returns):
        past = returns[max(0, t - VOL_WINDOW):t]
        vol = float(np.std(past, ddof=1)) * math.sqrt(_TRADING_DAYS) if len(past) >= VOL_WINDOW else 0.0
        share = min(1.0, TARGET_VOL / vol) if vol > 0 else 1.0
        mix.append(mix[-1] * (1.0 + float(r)))
        calm.append(calm[-1] * (1.0 + share * float(r)))
    return days, mix, calm


def _rebased(days: list[str], levels: list[float], wanted: list[str]) -> list[float | None]:
    first = _at(days, levels, wanted[0]) if wanted else None
    if not first:
        return [None] * len(wanted)
    out = [_at(days, levels, d) for d in wanted]
    return [None if v is None else round(v / first * 100.0, 4) for v in out]


def comparator_indexes(
    db: Session, wanted: list[str], *, rate_cache: dict | None = None,
) -> dict[str, Any]:
    """The two comparators on the *wanted* days (ISO dates, ascending), 100 at the first of them."""
    from app.foundation.eur_prices import eur_closes

    empty: list[float | None] = [None] * len(wanted)
    if not wanted:
        return {"ucits_mix": [], "calm_mix": [], "as_of": None}
    cache = rate_cache if rate_cache is not None else {}
    # The volatility needs a quarter of history before the first day asked for.
    span = (date.today() - date.fromisoformat(wanted[0])).days + 150
    closes = [eur_closes(db, symbol, days=span, rate_cache=cache) for symbol in UCITS_MIX]
    days, mix, calm = mix_levels(closes)
    if not days:
        return {"ucits_mix": empty, "calm_mix": list(empty), "as_of": None}
    return {"ucits_mix": _rebased(days, mix, wanted), "calm_mix": _rebased(days, calm, wanted),
            # The last day all three funds have a close: later days only carry it forward.
            "as_of": days[-1]}
