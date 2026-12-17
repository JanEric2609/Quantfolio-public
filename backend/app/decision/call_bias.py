"""Per-call against per-day scoring of a sleeve's paper trades (research scan 2026-12-14, arXiv 2611.38503).

The paper's point: calls made on the same day by the same model are not independent, so a hit rate counted per call
looks firmer than the portfolio those calls form. This module reports both for the resolved checks of one sleeve
(``paper_trade_checks``, each marked against MSCI World over 21 trading days):

* **per call**: the share of calls that beat the index and a t-statistic that treats every call as independent;
* **per day**: the calls of one trading day averaged into one number (an equal-weight basket), the share of days with
  a positive basket and the t-statistic over days, which is the honest sample size when the calls of a day move together;
* **long share**: buys over all calls, a sleeve that is nearly always long mostly measures the market's drift;
* the **design effect** (calls per day over the variance ratio) and the intraclass correlation of calls within a day.

A measurement only: nothing here gates a trade, an alert or a ladder step. Pure functions plus :func:`compute`.
"""
from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Any

import numpy as np

#: Days with a resolved basket before the per-day numbers are more than counts.
MIN_DAYS = 20


def _t(values: np.ndarray) -> float | None:
    n = values.size
    if n < 3:
        return None
    sd = float(values.std(ddof=1))
    return float(values.mean() / (sd / np.sqrt(n))) if sd > 0 else None


def _icc(groups: list[np.ndarray]) -> float | None:
    """One-way ANOVA intraclass correlation of the call excess within a day; None with too little data."""
    groups = [g for g in groups if g.size]
    k = len(groups)
    n = sum(g.size for g in groups)
    if k < 2 or n <= k:
        return None
    grand = np.concatenate(groups).mean()
    ssb = sum(g.size * (g.mean() - grand) ** 2 for g in groups)
    ssw = sum(((g - g.mean()) ** 2).sum() for g in groups)
    msb, msw = ssb / (k - 1), ssw / (n - k)
    m0 = (n - sum(g.size**2 for g in groups) / n) / (k - 1)
    denom = msb + (m0 - 1) * msw
    return float((msb - msw) / denom) if denom > 0 else None


def compute(calls: Sequence[tuple[date, str, float | None]]) -> dict[str, Any]:
    """*calls*: ``(day, side, excess)`` with *excess* the call's return minus the index's over its horizon, in the
    trade's direction (``None`` while unresolved). Returns the per-call and per-day figures described above."""
    buys = sum(1 for _, side, _ in calls if side == "buy")
    resolved = [(d, x) for d, _, x in calls if x is not None and np.isfinite(x)]
    out: dict[str, Any] = {
        "calls": len(calls), "resolved_calls": len(resolved),
        "buy_share": round(buys / len(calls), 4) if calls else None,
        "days": 0, "enough": False,
        "call_hit_rate": None, "call_t": None, "day_hit_rate": None, "day_t": None,
        "design_effect": None, "icc": None,
        "reading": (
            "Per call counts every trade as independent; per day averages the trades of one day first. A per-call t far "
            "above the per-day t means the calls move together and the hit rate overstates the evidence. Counts only "
            f"until {MIN_DAYS} days have resolved."
        ),
    }
    if not resolved:
        return out
    by_day: dict[date, list[float]] = {}
    for d, x in resolved:
        by_day.setdefault(d, []).append(x)
    x_all = np.array([x for _, x in resolved], dtype=float)
    groups = [np.array(v, dtype=float) for v in by_day.values()]
    baskets = np.array([g.mean() for g in groups], dtype=float)
    out.update(
        days=len(groups), enough=len(groups) >= MIN_DAYS,
        call_hit_rate=round(float((x_all > 0).mean()), 4), call_t=_round(_t(x_all)),
        day_hit_rate=round(float((baskets > 0).mean()), 4), day_t=_round(_t(baskets)),
        icc=_round(_icc(groups)),
    )
    ct, dt = _t(x_all), _t(baskets)
    if ct is not None and dt is not None and dt != 0:
        out["design_effect"] = round(float((ct / dt) ** 2), 2)
    return out


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 3)
