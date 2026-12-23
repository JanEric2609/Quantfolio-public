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

from app.foundation.forecast_verification import block_se
from app.foundation.quant_metrics import historical_cvar

MARKET_FALLS = (0.10, 0.20, 0.30)
MIN_COMMON = 250
CONFIDENCE = 0.975
#: Scenario backtest (L-R1): the sensitivity and error band come from the year before each day only.
BACKTEST_WINDOW = 250
BACKTEST_MIN_DAYS = 250
BAND_Z = 1.645  # a 90 % band
BIG_DAY = 0.02
SE_BLOCK = 10
#: Reverse stress (L-R4): the falls asked about, the window a fall may take, and what counts as a rough market.
REVERSE_LOSSES = (0.10, 0.20, 0.30)
REVERSE_HORIZON = 21
ROUGH_SHARE = 0.25
NEIGHBOUR_BAND = 0.25
MIN_NEIGHBOURS = 5


def rough_days(book: np.ndarray, horizon: int = REVERSE_HORIZON, share: float = ROUGH_SHARE) -> np.ndarray:
    """Which days sit in the most volatile *share* of trailing windows of the book (correlations rise there)."""
    vol = np.full(len(book), np.nan)
    for t in range(horizon - 1, len(book)):
        vol[t] = float(np.std(book[t - horizon + 1:t + 1], ddof=1))
    return vol >= np.nanquantile(vol, 1.0 - share)


def neighbour_windows(holdings: np.ndarray, weights: np.ndarray, loss: float,
                      horizon: int = REVERSE_HORIZON) -> np.ndarray:
    """Each holding's return in the separate past windows where the book lost about *loss* (rows are windows).

    Windows that lost within a quarter of the target, taken closest first and never overlapping.
    """
    if len(holdings) < horizon:
        return np.empty((0, holdings.shape[1]))
    growth = np.cumprod(1.0 + holdings, axis=0)
    base = np.vstack([np.ones(holdings.shape[1]), growth])
    moves = base[horizon:] / base[:-horizon] - 1.0
    lost = -(moves @ weights)
    near = np.flatnonzero(np.abs(lost - loss) <= NEIGHBOUR_BAND * loss)
    taken: list[int] = []
    for i in sorted(near, key=lambda i: abs(lost[i] - loss)):
        if all(abs(i - j) >= horizon for j in taken):
            taken.append(int(i))
    return moves[taken]


def reverse_stress(weights: dict[str, float], series: dict[str, dict[str, float]], value_eur: float,
                   names: dict[str, str] | None = None) -> dict[str, Any] | None:
    """Start from the loss and ask what each holding most likely did (roadmap L-R4).

    Gaussian form: the conditional mean of the holdings given that the book lost that much, with a covariance from
    the rough-market days only. The second view averages the real past windows that lost about as much, shown only
    when there are at least ``MIN_NEIGHBOURS`` separate ones.
    """
    keys = [k for k in weights if k in series]
    days = sorted(set.intersection(*(set(series[k]) for k in keys))) if keys else []
    if len(days) < MIN_COMMON or value_eur <= 0:
        return None
    w = np.array([weights[k] for k in keys])
    w = w / w.sum()
    r = np.array([[series[k][d] for k in keys] for d in days])
    local = r[rough_days(r @ w)]
    cov = np.atleast_2d(np.cov(local, rowvar=False, ddof=1))
    var = float(w @ cov @ w)
    if var <= 0:
        return None
    per_unit = cov @ w / var  # each holding's move for a book loss of 1
    scenarios = []
    for loss in REVERSE_LOSSES:
        near = neighbour_windows(r, w, loss)
        seen = near.mean(axis=0) if len(near) >= MIN_NEIGHBOURS else None
        rows = [{"name": (names or {}).get(k, k), "move": round(float(-loss * per_unit[i]), 4),
                 "loss_eur": round(float(loss * per_unit[i] * w[i] * value_eur), 2),
                 "seen_move": None if seen is None else round(float(seen[i]), 4)}
                for i, k in enumerate(keys)]
        rows.sort(key=lambda row: -row["loss_eur"])
        scenarios.append({"loss": loss, "loss_eur": round(loss * value_eur, 2), "windows": int(len(near)), "rows": rows})
    return {"horizon_days": REVERSE_HORIZON, "rough_days": int(len(local)), "days": len(days),
            "min_windows": MIN_NEIGHBOURS, "scenarios": scenarios}


def market_sensitivity(asset: dict[str, float], bench: dict[str, float]) -> float | None:
    """Slope of the asset's daily returns on the benchmark's over their common days; None if under 250 days or flat bench."""
    days = sorted(set(asset) & set(bench))
    if len(days) < MIN_COMMON:
        return None
    a = np.array([asset[d] for d in days])
    b = np.array([bench[d] for d in days])
    var = float(np.var(b, ddof=1))
    return None if var <= 0 else float(np.cov(a, b, ddof=1)[0, 1] / var)


def scenario_backtest(book: list[float], bench: list[float], window: int = BACKTEST_WINDOW) -> dict[str, Any] | None:
    """How often the sensitivity model was right when fed the market move that actually happened.

    For each day after the first ``window``, sensitivity and residual spread are estimated on the ``window`` days
    before it, then the benchmark's real move that day predicts the book's. The model claims a 90 % band; the share
    of days inside it is reported with a block standard error (neighbouring days are not independent), and big
    market days (2 % or more) are counted separately because that is when the stress card is read. None when fewer
    than ``BACKTEST_MIN_DAYS`` days can be tested.
    """
    y, x = np.asarray(book, dtype=float), np.asarray(bench, dtype=float)
    inside: list[bool] = []
    big: list[tuple[bool, bool]] = []  # (inside, a fall that was worse than the band)
    for t in range(window, len(y)):
        xw, yw = x[t - window:t], y[t - window:t]
        var = float(np.var(xw, ddof=1))
        if var <= 0:
            continue
        beta = float(np.cov(yw, xw, ddof=1)[0, 1]) / var
        alpha = float(yw.mean() - beta * xw.mean())
        sd = float(np.std(yw - alpha - beta * xw, ddof=2))
        error = float(y[t] - alpha - beta * x[t])
        hit = abs(error) <= BAND_Z * sd + 1e-12
        inside.append(hit)
        if abs(x[t]) >= BIG_DAY:
            big.append((hit, x[t] < 0 and error < -BAND_Z * sd - 1e-12))
    n = len(inside)
    if n < BACKTEST_MIN_DAYS:
        return None
    hits = np.asarray(inside, dtype=float)
    se = block_se([bool(h) for h in hits], [i // SE_BLOCK for i in range(n)]) or 0.0
    return {
        "days": n, "inside_share": round(float(hits.mean()), 4), "claimed_share": 0.9, "standard_error": round(se, 4),
        "big_days": len(big), "big_inside": sum(1 for h, _ in big if h), "big_falls_worse": sum(1 for _, w in big if w),
    }


def factor_report(
    weights: dict[str, float], series: dict[str, dict[str, float]], bench: dict[str, float], value_eur: float,
    names: dict[str, str] | None = None,
) -> dict[str, Any]:
    """The two lenses for ``weights`` (shares of the securities value) on ``series`` (daily returns per holding), pure."""
    wsum = sum(weights.values())
    if wsum <= 0 or value_eur <= 0 or not series:
        return {"available": False, "reason": "Not enough price history."}
    w = {k: v / wsum for k, v in weights.items()}
    betas = {k: market_sensitivity(series[k], bench) for k in w}
    known = {k for k, b in betas.items() if b is not None}
    out: dict[str, Any] = {"available": True, "market": None, "everything_at_once": None, "backtest": None,
                           "reverse": reverse_stress(w, series, value_eur, names)}
    shared = sorted(set(bench).intersection(*(set(series[k]) for k in w)))
    out["backtest"] = scenario_backtest([sum(w[k] * series[k][d] for k in w) for d in shared], [bench[d] for d in shared])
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
    out = factor_report(inp["weights"], inp["series"], inp["bench"], inp["total"], inp.get("names"))
    own_share = sum(v for k, v in inp["weights"].items() if k in inp["own_keys"])
    return {**base, **out, "own_history_share": round(own_share, 4), "uncovered_share": inp.get("uncovered_share", 0.0),
            "note": "Each holding falls by its own measured sensitivity to the benchmark. 'Everything at once' sets every holding's "
                    "bad day on the same day. About ten years of euro returns; no rates or credit factor is modelled."}
