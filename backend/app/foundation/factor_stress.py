"""Market-sensitivity and "everything at once" stress of today's weights (roadmap R5 v1, 21 Dec 2026).

Two lenses a uniform shock cannot give:
* each holding falls by its *own* measured sensitivity to the benchmark (a fund that moves half as much as the index
  loses half as much), summed over today's weights, for market falls of 10, 20 and 30 %;
* the correlation-to-one case: every holding has its own bad day (its 97.5 % expected shortfall) on the same day,
  against the book's measured one. The gap is what diversification has been worth in the tails.
Measured on about ten years of euro returns; no probabilities, estimates only. Rates and credit factors need bond
holdings and are not modelled: the book has none to speak of.
"""
from __future__ import annotations

from typing import Any

import numpy as np
from sqlalchemy.orm import Session

from app.foundation.quant_metrics import historical_cvar

MARKET_FALLS = (0.10, 0.20, 0.30)
MIN_COMMON = 250
CONFIDENCE = 0.975


def market_sensitivity(asset: dict[str, float], bench: dict[str, float]) -> float | None:
    """Slope of the asset's daily returns on the benchmark's over their common days; None if under 250 days or flat bench."""
    days = sorted(set(asset) & set(bench))
    if len(days) < MIN_COMMON:
        return None
    a = np.array([asset[d] for d in days])
    b = np.array([bench[d] for d in days])
    var = float(np.var(b, ddof=1))
    return None if var <= 0 else float(np.cov(a, b, ddof=1)[0, 1] / var)


def factor_report(
    weights: dict[str, float], series: dict[str, dict[str, float]], bench: dict[str, float], value_eur: float,
) -> dict[str, Any]:
    """The two lenses for ``weights`` (shares of the securities value) on ``series`` (daily returns per holding), pure."""
    wsum = sum(weights.values())
    if wsum <= 0 or value_eur <= 0 or not series:
        return {"available": False, "reason": "Not enough price history."}
    w = {k: v / wsum for k, v in weights.items()}
    betas = {k: market_sensitivity(series[k], bench) for k in w}
    known = {k for k, b in betas.items() if b is not None}
    out: dict[str, Any] = {"available": True, "market": None, "everything_at_once": None}
    if known:
        covered = sum(w[k] for k in known)
        book_beta = sum(w[k] * betas[k] for k in known) / covered  # type: ignore[operator]
        out["market"] = {
            "book_sensitivity": round(book_beta, 2), "covered_share": round(covered, 4),
            "rows": [{"fall": f, "loss_eur": round(book_beta * f * value_eur * covered, 2), "loss_pct": round(book_beta * f * covered, 4)}
                     for f in MARKET_FALLS],
        }
    days = sorted(set.intersection(*(set(series[k]) for k in w)))
    if len(days) >= MIN_COMMON:
        book = [sum(w[k] * series[k][d] for k in w) for d in days]
        own = {k: historical_cvar([series[k][d] for d in days], CONFIDENCE) for k in w}
        together = sum(w[k] * own[k] for k in w)
        measured = historical_cvar(book, CONFIDENCE)
        out["everything_at_once"] = {
            "together_pct": round(together, 4), "measured_pct": round(measured, 4),
            "together_eur": round(together * value_eur, 2), "measured_eur": round(measured * value_eur, 2),
            "diversification_worth_pct": round(1 - measured / together, 4) if together > 0 else None,
        }
    if out["market"] is None and out["everything_at_once"] is None:
        return {"available": False, "reason": "Not enough price history."}
    return out


def book_factor_stress(db: Session, user_id: str) -> dict[str, Any]:
    from app.foundation.tail_risk import book_return_inputs

    base: dict[str, Any] = {"estimate": True, "not_tax_advice": True, "currency": "EUR"}
    inp = book_return_inputs(db, user_id)
    if not inp["ok"]:
        return {**base, "available": False, "reason": inp["reason"]}
    out = factor_report(inp["weights"], inp["series"], inp["bench"], inp["total"])
    own_share = sum(v for k, v in inp["weights"].items() if k in inp["own_keys"])
    return {**base, **out, "own_history_share": round(own_share, 4), "uncovered_share": inp.get("uncovered_share", 0.0),
            "note": "Each holding falls by its own measured sensitivity to the benchmark. 'Everything at once' sets every holding's "
                    "bad day on the same day. About ten years of euro returns; no rates or credit factor is modelled."}
