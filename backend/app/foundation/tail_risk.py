"""Tail risk of today's weights with honest error bars (roadmap R4, 21 Dec 2026).

Takes a long daily return series of the book's present weights (each holding on its own prices, a stand-in index
where it has too little history), then reports one-day historical VaR and expected shortfall at 95 and 97.5 %
with moving-block bootstrap intervals, and a backtest of the 95 % VaR on that same history (Kupiec proportion-of-
failures test): did a rolling 250-day VaR get exceeded about 5 % of days? The VaR and ES kernels are the owners'
in ``quant_metrics``; this module adds only the intervals and the exceedance test. Estimates, not forecasts.
"""
from __future__ import annotations

import math
import time
from collections.abc import Callable, Sequence
from datetime import date
from typing import Any

import numpy as np
from scipy.stats import chi2
from scipy.stats import t as student_t
from sqlalchemy.orm import Session

from app.foundation.forecast_verification import block_se
from app.foundation.quant_metrics import historical_cvar, historical_var

MIN_DAYS = 500
BACKTEST_WINDOW = 250
BOOT_RUNS = 400
BLOCK = 10
#: Block length for the standard error of the breach rate: three months, longer than a volatility spell usually lasts.
SE_BLOCK_DAYS = 63


def bootstrap_interval(
    returns: Sequence[float], stat: Callable[[Sequence[float]], float], *, block: int = BLOCK, runs: int = BOOT_RUNS, seed: int = 7,
) -> tuple[float, float]:
    """5th and 95th percentile of ``stat`` over moving-block resamples (blocks keep volatility clustering)."""
    arr = np.asarray(returns, dtype=float)
    n = len(arr)
    if n < 2 * block:
        v = stat(list(arr))
        return v, v
    rng = np.random.default_rng(seed)
    n_blocks = math.ceil(n / block)
    starts = rng.integers(0, n - block + 1, size=(runs, n_blocks))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]).reshape(runs, -1)[:, :n]
    vals = [stat(list(arr[row])) for row in idx]
    lo, hi = np.percentile(vals, [5, 95])
    return float(lo), float(hi)


def kupiec_pof(breaches: int, n: int, p: float) -> dict[str, Any]:
    """Kupiec proportion-of-failures test: are ``breaches`` out of ``n`` days consistent with probability ``p``?"""
    if n <= 0 or not 0 < p < 1:
        return {"p_value": None}
    x = breaches
    rate = x / n

    def ll(q: float) -> float:
        return (n - x) * math.log(1 - q) + (x * math.log(q) if x else 0.0)

    stat = 2.0 * ((ll(rate) if 0 < rate < 1 else (0.0 if x in (0, n) else ll(rate))) - ll(p))
    return {"p_value": round(float(chi2.sf(max(stat, 0.0), 1)), 4), "rate": round(rate, 4)}


def var_backtest(returns: Sequence[float], confidence: float = 0.95, window: int = BACKTEST_WINDOW) -> dict[str, Any] | None:
    """Rolling historical VaR against the next day's return; None when the series is too short."""
    rs = list(returns)
    if len(rs) < window + 100:
        return None
    flags = [-rs[t] > historical_var(rs[t - window:t], confidence) for t in range(window, len(rs))]
    breaches, n, p = sum(flags), len(rs) - window, 1 - confidence
    test = kupiec_pof(breaches, n, p)
    # Breaches cluster, and Kupiec assumes they do not: a second p-value with a block standard error sits beside it.
    se = block_se(flags, [i // SE_BLOCK_DAYS for i in range(n)])
    if se:
        test["p_value_block"] = round(float(2 * student_t.sf(abs(breaches / n - p) / se, (n - 1) // SE_BLOCK_DAYS)), 4)
        test["standard_error"] = round(se, 4)
    return {"days": n, "breaches": breaches, "expected": round(n * p, 1), **test}


def tail_sample(returns: Sequence[float], var: float, gap: int = BLOCK) -> dict[str, int]:
    """How much data a tail figure really rests on: the days beyond ``var`` and the separate spells they form.

    Bad days cluster, so ten of them in one month say less than ten spread over ten years: days at most ``gap``
    trading days apart count as one spell.
    """
    hits = [i for i, r in enumerate(returns) if -r >= var]
    spells = sum(1 for k, i in enumerate(hits) if k == 0 or i - hits[k - 1] > gap)
    return {"days": len(hits), "spells": spells}


def tail_report(returns: Sequence[float], value_eur: float) -> dict[str, Any]:
    """The tail table for a daily return series and a book worth ``value_eur`` (pure)."""
    rs = [float(r) for r in returns]
    if len(rs) < MIN_DAYS:
        return {"available": False, "reason": f"Needs about {MIN_DAYS} trading days of history; found {len(rs)}."}
    rows = []
    for conf in (0.95, 0.975):
        sample = tail_sample(rs, historical_var(rs, conf))
        for label, fn in (("VaR", historical_var), ("Expected shortfall", historical_cvar)):
            point = fn(rs, conf)
            lo, hi = bootstrap_interval(rs, lambda s, fn=fn, c=conf: fn(s, c))
            rows.append({"measure": label, "confidence": conf, "one_day": round(point, 4), "low": round(lo, 4), "high": round(hi, 4),
                         "tail_days": sample["days"], "tail_spells": sample["spells"],
                         "one_day_eur": round(point * value_eur, 2), "low_eur": round(lo * value_eur, 2), "high_eur": round(hi * value_eur, 2)})
    bt = var_backtest(rs)
    return {"available": True, "days": len(rs), "rows": rows, "backtest_95": bt, "backtest_975": var_backtest(rs, 0.975),
            "note": "One-day losses of today's weights on past prices, 90% bootstrap range. Overlapping or short samples understate "
                    "the far tail; this is an estimate, not a limit."}


_RETURNS_TTL_S = 600
_returns_memo: dict[tuple[int, str, int], tuple[float, dict[str, float]]] = {}


def reset_inputs_memo() -> None:
    _returns_memo.clear()


def _daily_returns(db: Session, symbol: str, days: int) -> dict[str, float]:
    """A symbol's daily euro returns, kept ten minutes: the tail, replay and factor views each read ten years of
    prices per holding, and a cold cache may reach the provider. Weights are never kept, so a sync shows at once."""
    from app.foundation.eur_prices import eur_closes, returns_by_date

    key = (id(db.get_bind()), symbol, days)
    hit = _returns_memo.get(key)
    if hit and time.monotonic() - hit[0] < _RETURNS_TTL_S:
        return hit[1]
    out = returns_by_date(eur_closes(db, symbol, days=days))
    if out:
        _returns_memo[key] = (time.monotonic(), out)
    return out


def book_return_inputs(db: Session, user_id: str) -> dict[str, Any]:
    """Today's weights and each holding's daily euro returns (~10 years), a stand-in index where history is short.

    Returns ``{"ok": False, "reason": ...}`` or ``{"ok": True, "total", "weights", "series", "own_keys", "bench"}``;
    ``bench`` is the benchmark's daily returns (empty if unavailable). Shared by the tail and factor-stress views.
    """
    from app.foundation.eur_prices import benchmark_ticker
    from app.foundation.live_positions import asset_type_for, combined_positions
    from app.foundation.stress_episodes import PROXY_SYMBOLS

    positions = [p for p in combined_positions(db, user_id, include_unreconciled=True)
                 if p.value > 0 and asset_type_for(p.security_type) != "derivative"]
    total = float(sum(p.value for p in positions))
    if total <= 0:
        return {"ok": False, "reason": "No synced securities yet."}
    days = 3650
    bench_symbol = benchmark_ticker(db)
    bench = _daily_returns(db, bench_symbol, days)
    proxy: dict[str, float] = {}
    for sym in (bench_symbol, *(s for s, _ in PROXY_SYMBOLS)):
        proxy = bench if sym == bench_symbol else _daily_returns(db, sym, days)
        if len(proxy) >= MIN_DAYS:
            break
    series: dict[str, dict[str, float]] = {}
    own_keys: set[str] = set()
    for p in positions:
        r = _daily_returns(db, p.ticker, days) if p.ticker else {}
        if len(r) >= MIN_DAYS:
            series[p.key] = r
            own_keys.add(p.key)
        elif len(proxy) >= MIN_DAYS:
            series[p.key] = proxy
    if not series:
        return {"ok": False, "reason": "Not enough price history."}
    weights = {p.key: float(p.value) / total for p in positions if p.key in series}
    # A holding with neither own history nor a stand-in is left out; its share is reported, never silently dropped.
    return {"ok": True, "total": total, "weights": weights, "series": series, "own_keys": own_keys, "bench": bench,
            "names": {p.key: getattr(p, "name", None) or p.key for p in positions},
            "uncovered_share": round(max(0.0, 1.0 - sum(weights.values())), 4)}


def book_tail_risk(db: Session, user_id: str) -> dict[str, Any]:
    """Build ~10 years of daily returns of today's weights and report the tail table."""
    base: dict[str, Any] = {"estimate": True, "not_tax_advice": True, "currency": "EUR"}
    inp = book_return_inputs(db, user_id)
    if not inp["ok"]:
        return {**base, "available": False, "reason": inp["reason"]}
    w, series = inp["weights"], inp["series"]
    wsum = sum(w.values())
    common = sorted(set.intersection(*(set(s) for s in series.values())))
    rets = [sum(w[k] / wsum * series[k][d] for k in w) for d in common]
    out = tail_report(rets, inp["total"])
    if out.get("available"):
        own_share = sum(w[k] for k in inp["own_keys"] if k in w)
        out.update({"from": common[0], "to": common[-1], "own_history_share": round(own_share, 4),
                    "uncovered_share": inp.get("uncovered_share", 0.0),
                    "history_years": round((date.fromisoformat(common[-1]) - date.fromisoformat(common[0])).days / 365.25, 1)})
    return {**base, **out}
