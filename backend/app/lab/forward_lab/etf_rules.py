"""Three slow ETF rules as forward shadow candidates (roadmap A1, ADR 0029 phase 2; pre-registered 2026-12-14).

The question is *drawdown and volatility*, not return: the paper review of 9 Dec found slow trend and volatility
control reduce the worst fall on index mixes (Kurth et al. 2026; Boyd et al. 2026), while tactical rules in small ETF
universes have not beaten passive on Sharpe. So every rule is judged against buy-and-hold of the same ETF, on max
drawdown and annualised volatility first, return second. Nothing here sizes, advises or sends anything.

Rules (constants frozen at registration; changing one is a new trial). Month-end signal, weights held until the next
month-end, risk leg = the benchmark ETF (``EUNL.DE``), out-of-market leg = a money-market ETF (``XEON.DE``; 0 % and
flagged when its bars are missing):

* ``sma10``  - Faber: fully in the risk ETF while its close is above the mean of its last 10 month-end closes, else cash.
* ``volmom`` - in only while the 12-1 month return is positive, sized ``min(1, 10 % / 63-day volatility)``, else cash.
* ``volctl`` - always sized ``min(1, 10 % / 63-day volatility)``, the rest in cash.

Costs: 5 bp per unit of weight traded at each rebalance (Boyd et al.). Pure functions on closes, plus :func:`compute`.
"""
from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

import numpy as np
import pandas as pd

from app.foundation.quant_metrics import annualised_volatility, max_drawdown

START = date(2026, 12, 14)
RISK_LEG = "benchmark"
CASH_TICKER = "XEON.DE"
RULES = ("sma10", "volmom", "volctl")
TARGET_VOL = 0.10
VOL_WINDOW = 63
SMA_MONTHS = 10
MOM_LONG, MOM_SKIP = 252, 21
COST_BP = 5.0
HISTORY_DAYS = 1800
MIN_DAYS = MOM_LONG + 30


def month_end_positions(days: list[str]) -> list[int]:
    """Positions of the last trading day of each *completed* month in ``days`` (sorted ISO dates)."""
    return [i for i in range(len(days) - 1) if days[i][:7] != days[i + 1][:7]]


def target_weight(rule: str, closes: pd.Series, pos: int, month_end_closes: list[float]) -> float | None:
    """Risk-ETF weight for the month after position ``pos`` (close known), or ``None`` without enough history."""
    if pos < MOM_LONG:
        return None
    rets = closes.iloc[pos - VOL_WINDOW:pos + 1].pct_change().dropna()
    vol = float(annualised_volatility(rets.tolist())) if len(rets) > 1 else 0.0
    scaled = 1.0 if vol <= 0 else min(1.0, TARGET_VOL / vol)
    if rule == "volctl":
        return scaled
    if rule == "sma10":
        if len(month_end_closes) < SMA_MONTHS:
            return None
        return 1.0 if float(closes.iloc[pos]) > float(np.mean(month_end_closes[-SMA_MONTHS:])) else 0.0
    if rule == "volmom":
        mom = float(closes.iloc[pos - MOM_SKIP] / closes.iloc[pos - MOM_LONG] - 1)
        return scaled if mom > 0 else 0.0
    raise ValueError(rule)


def rule_returns(rule: str, risk: pd.Series, cash: pd.Series | None) -> tuple[pd.Series, float | None]:
    """Daily net returns of a rule (index = dates it was invested) and the weight now in force."""
    days = [str(d) for d in risk.index]
    r_ret = risk.pct_change().fillna(0.0).to_numpy()
    c_ret = (cash.reindex(risk.index).ffill().pct_change().fillna(0.0).to_numpy() if cash is not None else np.zeros(len(days)))
    ends = month_end_positions(days)
    me_closes = [float(risk.iloc[i]) for i in ends]
    weight = np.full(len(days), np.nan)
    last_w = None
    for k, pos in enumerate(ends):
        w = target_weight(rule, risk, pos, me_closes[:k + 1])
        if w is None:
            continue
        nxt = ends[k + 1] if k + 1 < len(ends) else len(days) - 1
        weight[pos + 1:nxt + 1] = w
        last_w = w
    out = np.full(len(days), np.nan)
    prev = 0.0
    for i in range(len(days)):
        w = weight[i]
        if np.isnan(w):
            continue
        cost = abs(w - prev) * COST_BP / 10000
        out[i] = w * r_ret[i] + (1 - w) * c_ret[i] - cost
        prev = w
    return pd.Series(out, index=risk.index).dropna(), last_w


def _stats(returns: pd.Series) -> dict[str, Any]:
    r = returns.dropna().tolist()
    if len(r) < 2:
        return {"days": len(r), "total_return": None, "ann_vol": None, "max_drawdown": None}
    return {
        "days": len(r),
        "total_return": float(np.prod([1 + x for x in r]) - 1),
        "ann_vol": float(annualised_volatility(r)),
        "max_drawdown": float(max_drawdown(r)["max_drawdown"]),
    }


def evaluate(risk: pd.Series, cash: pd.Series | None, start: date) -> dict[str, Any]:
    """Per rule and for buy-and-hold: history (from the first day every rule is live) and forward (from ``start``)."""
    series: dict[str, pd.Series] = {}
    weights: dict[str, float | None] = {}
    for rule in RULES:
        series[rule], weights[rule] = rule_returns(rule, risk, cash)
    series["buy_hold"] = risk.pct_change().dropna()
    first = max(str(s.index[0]) for s in series.values() if len(s))
    fwd = {str(d) for d in risk.index if date.fromisoformat(str(d)) >= start}
    out: dict[str, Any] = {"history": {}, "forward": {}, "weights_now": weights}
    for name, s in series.items():
        hist: pd.Series = s.loc[[i for i in s.index if str(i) >= first]]
        out["history"][name] = _stats(hist)
        out["forward"][name] = _stats(hist.loc[[i for i in hist.index if str(i) in fwd]])
    out["history_from"] = first
    return out


def compute(db: Any, bench: pd.Series) -> dict[str, Any]:
    """Nightly: load the money-market leg, evaluate every rule on the benchmark ETF's closes; the caller stores it."""
    from app.foundation import eur_prices

    risk = bench.dropna().astype(float)
    result: dict[str, Any] = {
        "start": START.isoformat(), "risk_etf": "benchmark", "cash_etf": CASH_TICKER, "rules": list(RULES),
        "target_vol": TARGET_VOL, "cost_bp": COST_BP,
        "computed_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    if len(risk) < MIN_DAYS:
        return {**result, "status": "not_enough_history", "days": len(risk)}
    cash_map = eur_prices.eur_closes(db, CASH_TICKER, days=HISTORY_DAYS, allow_live=False, final_only=True)
    cash = pd.Series(cash_map, dtype=float) if cash_map else None
    return {**result, "status": "ok", "cash_leg": "priced" if cash is not None else "none_zero_percent",
            **evaluate(risk, cash, START)}
