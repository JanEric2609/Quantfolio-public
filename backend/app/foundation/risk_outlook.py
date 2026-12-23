"""The book over 1 to 20 years, and the plan under stress (Risk tab, 23 Dec 2026).

A one-day loss figure says nothing about whether the plan still works. Goal-based planners (Ortec Finance's OPAL,
for one) show risk at the horizon the money is for: the range of outcomes, the chance of being behind, and what a
bad stretch would do. This does the same with the model the plan already uses (``wealth_planner``): real euros,
monthly contributions, one set of random paths, so every stress differs from the base case only by the stress.

Stresses on the plan (none of them has a probability; they are "what if this happens"):

* a fall like 2008 right away (the measured size where prices reach back, see ``stress_episodes``);
* the same fall in the last year, when the pot is biggest and there is no time to recover;
* three flat years at the start;
* returns two points a year lower for the whole horizon.

Chances of a fall "along the way" are read at month ends, so they understate the deepest daily low. Estimates only.
"""
from __future__ import annotations

from dataclasses import replace
from typing import Any

import numpy as np
from sqlalchemy.orm import Session

from app.foundation.wealth_planner import PlanInputs, draws, growth_paths, wealth_from

HORIZONS = (1, 3, 5, 10, 20)
FALLS = (0.20, 0.35)
FLAT_MONTHS = 36
LOWER_RETURN = 0.02
#: Used only if no 2008 episode, measured or rounded, can be read.
DEFAULT_CRASH = -0.50


def _stressed(name: str, growth: np.ndarray, p: PlanInputs, crash: float, months: int) -> np.ndarray:
    g = growth[:, :months].copy()
    if name == "crash_now":
        g[:, 0] *= 1.0 + crash
    elif name == "crash_late":
        g[:, max(0, months - 12)] *= 1.0 + crash
    elif name == "flat_years":
        g[:, :FLAT_MONTHS] = 1.0
    elif name == "lower_returns":
        g *= ((1.0 + p.real_return - LOWER_RETURN) / (1.0 + p.real_return)) ** (1.0 / 12.0)
    return g


def _summary(wealth: np.ndarray, contributed: float, goal: float | None) -> dict[str, Any]:
    end = wealth[:, -1]
    q = np.percentile(end, [5, 25, 50, 75, 95])
    return {
        "p5": round(float(q[0]), 2), "p25": round(float(q[1]), 2), "p50": round(float(q[2]), 2),
        "p75": round(float(q[3]), 2), "p95": round(float(q[4]), 2),
        "p_below_paid_in": round(float(np.mean(end < contributed)), 4),
        "goal_probability": None if not goal else round(float(np.mean(end >= goal)), 4),
    }


def outlook(p: PlanInputs, crash: float, horizons: tuple[int, ...] = HORIZONS) -> list[dict[str, Any]]:
    """One row per horizon: the base case, the chances of a deep fall along the way, and the stressed plan."""
    p = replace(p, years=max(horizons))
    z, e = draws(p)
    growth = growth_paths(p, 0.0, True, z, e)
    # Worst fall from a running high of the invested money alone (contributions excluded), path by path.
    index = np.cumprod(growth, axis=1)
    peak = np.maximum(np.maximum.accumulate(index, axis=1), 1.0)
    worst_so_far = np.maximum.accumulate(1.0 - index / peak, axis=1)
    base_wealth = wealth_from(p, growth)
    rows = []
    for years in horizons:
        months = years * 12
        contributed = p.start_value + p.monthly_contribution * months
        names = ["crash_now", "lower_returns"]
        if years >= 3:
            names = ["crash_now", "crash_late", "flat_years", "lower_returns"]
        rows.append({
            "years": years,
            "paid_in": round(contributed, 2),
            "base": _summary(base_wealth[:, : months + 1], contributed, p.goal),
            "falls": [{"fall": f, "probability": round(float(np.mean(worst_so_far[:, months - 1] >= f)), 4)} for f in FALLS],
            "stresses": [
                {"id": n, **_summary(wealth_from(p, _stressed(n, growth, p, crash, months)), contributed, p.goal)}
                for n in names
            ],
        })
    return rows


def book_outlook(db: Session, user_id: str) -> dict[str, Any]:
    from app.foundation.stress_episodes import measured_episodes
    from app.foundation.wealth_planner import book_plan_inputs
    from app.foundation.xray import book_xray

    base: dict[str, Any] = {"estimate": True, "not_tax_advice": True, "currency": "EUR", "real_terms": True}
    # The same book value as the stress board above it on the Risk tab (securities, no warrants).
    xray = book_xray(db, user_id)
    value = float(xray["securities_value"]) if xray.get("available") else 0.0
    inputs, vol_source = book_plan_inputs(db, user_id, years=max(HORIZONS), paths=5_000, start_value=value)
    if inputs.start_value <= 0:
        return {**base, "available": False, "reason": "No synced securities yet."}
    gfc = next((r for r in measured_episodes(db) if r["id"] == "gfc_2008"), None)
    crash = float(gfc["shock"]) if gfc else DEFAULT_CRASH
    return {
        **base, "available": True,
        "start_value_eur": round(inputs.start_value, 2), "monthly_contribution_eur": inputs.monthly_contribution,
        "goal_eur": inputs.goal, "real_return": inputs.real_return, "volatility": round(inputs.volatility, 4),
        "volatility_source": vol_source, "crash": round(crash, 4), "crash_measured": bool(gfc and gfc["source"] == "measured"),
        "horizons": outlook(inputs, crash),
    }
