"""Will the money last through retirement? For the family pages (and anyone's own book).

Real terms throughout (today's euros), before tax. Saving runs until the retirement
age, then a fixed monthly amount is drawn. Paths come from the projection's model
(``wealth_planner``: log returns, fat tails, drift uncertainty), with one constant
mix of shares, bonds and cash. Every assumption is returned so the page can show it.
"""
from __future__ import annotations

import json
import math
from typing import Any

import numpy as np
from sqlalchemy.orm import Session

from app.foundation.asset_class import asset_class_of
from app.foundation.live_positions import synced_cash
from app.foundation.models.entities import UserPreference
from app.foundation.settings import get_public_settings
from app.foundation.wealth_planner import (
    DEFAULT_CMA_REAL_RETURN,
    DEFAULT_VOLATILITY,
    PlanInputs,
    draws,
    growth_paths,
)
from app.foundation.whole_book import whole_book

#: (real compound return a year, volatility a year). Shares use the capital-market setting.
BONDS = (0.015, 0.06)
CASH = (0.0, 0.01)
END_AGE = 100
#: The age the money should reach, and the share of paths that must get there for an amount to count as safe.
TARGET_AGE = 95
SAFE_SHARE = 0.9
PATHS = 4_000
FIELDS = ("age", "retire_age", "monthly_saving", "monthly_need", "savings")


def saved_inputs(db: Session, user_id: str) -> dict[str, Any] | None:
    row = db.get(UserPreference, user_id)
    if row is None or not row.retirement_json:
        return None
    try:
        raw = json.loads(row.retirement_json)
    except ValueError:
        return None
    return {k: raw.get(k) for k in FIELDS} if isinstance(raw, dict) else None


def book_now(db: Session, user_id: str) -> dict[str, float]:
    """The person's own money today and how it splits: securities plus cash at their banks."""
    buckets = {"shares": 0.0, "bonds": 0.0, "cash": 0.0}
    for line in whole_book(db, user_id):
        kind = asset_class_of(line.kind, line.name, line.isin)
        bucket = "bonds" if kind == "bonds" else "cash" if kind == "money_market" else "shares"
        buckets[bucket] += float(line.value)
    cash, _ = synced_cash(db, user_id)
    buckets["cash"] += max(0.0, float(cash))
    total = sum(buckets.values())
    shares = {k: (v / total if total > 0 else 0.0) for k, v in buckets.items()}
    return {"total": total, **shares}


def mix_assumptions(shares: float, bonds: float, equity_return: float) -> tuple[float, float]:
    """Real return and volatility of a constant mix; the rest is cash. Parts are treated as independent."""
    cash = max(0.0, 1.0 - shares - bonds)
    real = shares * equity_return + bonds * BONDS[0] + cash * CASH[0]
    vol = math.sqrt((shares * DEFAULT_VOLATILITY) ** 2 + (bonds * BONDS[1]) ** 2 + (cash * CASH[1]) ** 2)
    return real, vol


def _growth(age: int, real: float, vol: float) -> np.ndarray:
    p = PlanInputs(start_value=0, monthly_contribution=0, years=END_AGE - age, real_return=real, volatility=vol,
                   paths=PATHS)
    z, e = draws(p)
    return growth_paths(p, 0.0, True, z, e)


def _run(growth: np.ndarray, start: float, saving: float, need: float, saving_months: int) -> tuple[np.ndarray, np.ndarray]:
    """(wealth at each month end, month the money ran out or -1) per path."""
    paths, months = growth.shape
    wealth = np.empty((paths, months + 1))
    wealth[:, 0] = start
    out = np.full(paths, -1)
    w = np.full(paths, float(start))
    for t in range(months):
        if t < saving_months:
            w = (w + saving) * growth[:, t]
        else:
            short = (w < need) & (out < 0)
            out[short] = t
            w = np.maximum(w - need, 0.0) * growth[:, t]
        wealth[:, t + 1] = w
    return wealth, out


def _lasting(out: np.ndarray, months: int) -> float:
    """Share of paths that paid every month up to *months* from today."""
    return float(np.mean((out < 0) | (out >= months)))


def _safe_amount(growth: np.ndarray, start: float, saving: float, saving_months: int, target_months: int) -> float:
    """The most that can be drawn a month with the money reaching the target age in most paths."""
    low, high = 0.0, max(1_000.0, start / 60 + saving * 10)
    # Close to the target age the whole pot can go in a few months: widen until the amount is out of reach.
    for _ in range(20):  # bounded: an absurd return setting would otherwise never run out
        if _lasting(_run(growth[:, :target_months], start, saving, high, saving_months)[1], target_months) < SAFE_SHARE:
            break
        low, high = high, high * 2
    for _ in range(30):
        mid = (low + high) / 2
        _, out = _run(growth[:, :target_months], start, saving, mid, saving_months)
        if _lasting(out, target_months) >= SAFE_SHARE:
            low = mid
        else:
            high = mid
    return math.floor(low / 10) * 10.0


def simulate(*, age: int, retire_age: int, start: float, monthly_saving: float, monthly_need: float,
             shares: float, bonds: float, equity_return: float = DEFAULT_CMA_REAL_RETURN) -> dict[str, Any]:
    retire_age = max(retire_age, age)
    saving_months = (retire_age - age) * 12
    target_months = (TARGET_AGE - age) * 12
    real, vol = mix_assumptions(shares, bonds, equity_return)
    growth = _growth(age, real, vol)
    wealth, out = _run(growth, start, monthly_saving, monthly_need, saving_months)
    ran_out = np.where(out < 0, growth.shape[1], out)

    def age_at(percentile: int) -> int | None:
        month = float(np.percentile(ran_out, percentile, method="lower"))
        return None if month >= growth.shape[1] else age + int(month // 12)

    fan = []
    for year in range(END_AGE - age + 1):
        low, mid, high = np.percentile(wealth[:, 12 * year], (10, 50, 90))
        fan.append({"age": age + year, "low": float(low), "mid": float(mid), "high": float(high)})

    # The same plan with the money split differently: what the split itself changes.
    variants = []
    for name, s, b in (("cash", 0.0, 0.0), ("half", 0.5, 0.0), ("shares", 1.0, 0.0)):
        other = _growth(age, *mix_assumptions(s, b, equity_return))
        _, other_out = _run(other, start, monthly_saving, monthly_need, saving_months)
        variants.append({"mix": name, "lasting": _lasting(other_out, target_months)})

    return {
        "target_age": TARGET_AGE,
        "lasting": _lasting(out, target_months),
        "median_out_age": age_at(50),
        "bad_out_age": age_at(10),
        "safe_monthly": _safe_amount(growth, start, monthly_saving, saving_months, target_months),
        "at_retirement": float(np.median(wealth[:, saving_months])),
        "fan": fan,
        "variants": variants,
        "assumptions": {"start": start, "shares": shares, "bonds": bonds, "cash": max(0.0, 1 - shares - bonds),
                        "real_return": real, "volatility": vol},
        "estimate": True,
        "not_tax_advice": True,
    }


def answer(db: Session, user_id: str) -> dict[str, Any]:
    """Saved inputs, the person's money today and, once both are there, the result."""
    inputs = saved_inputs(db, user_id)
    book = book_now(db, user_id)
    base: dict[str, Any] = {"inputs": inputs, "book_total": book["total"], "result": None,
                            "estimate": True, "not_tax_advice": True}
    if inputs is None:
        return base
    start = inputs["savings"] if inputs.get("savings") is not None else book["total"]
    settings = get_public_settings(db)
    # An empty book has no split yet: assume half in shares, and say so through the assumptions.
    shares, bonds = (book["shares"], book["bonds"]) if book["total"] > 0 else (0.5, 0.0)
    base["result"] = simulate(
        age=int(inputs["age"]), retire_age=int(inputs["retire_age"]), start=float(start),
        monthly_saving=float(inputs.get("monthly_saving") or 0), monthly_need=float(inputs["monthly_need"]),
        shares=shares, bonds=bonds,
        equity_return=float(settings.get("mc_cma_real_return", DEFAULT_CMA_REAL_RETURN)),
    )
    return base


def save_inputs(db: Session, user_id: str, inputs: dict[str, Any]) -> None:
    row = db.get(UserPreference, user_id)
    if row is None:
        # An empty language means "not chosen" (see family.save_preferences).
        row = UserPreference(user_id=user_id, language="", ui_mode="simple")
        db.add(row)
    row.retirement_json = json.dumps({k: inputs.get(k) for k in FIELDS})
    db.commit()
