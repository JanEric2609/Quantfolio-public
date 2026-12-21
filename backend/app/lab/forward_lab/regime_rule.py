"""Plain rule vs the jump-model regime label, one fixed protocol (roadmap A2; pre-registered 2026-12-14).

FinRegimeBench-style rankings of regime models flip with the evaluation protocol, so the protocol is frozen here
before any result is read; changing a constant is a new trial.

* **Rule flag** on day d: the VIX close (FRED ``VIXCLS``, carried at most 5 days) is above 25, **or** the benchmark ETF's
  close is more than 10 % below its 252-day high.
* **Model flag** on day d: the label stored for d in ``regime_label_history`` is ``bear``. Labels only exist from the day
  the ledger started, so the comparison window is the days both flags exist.
* **Overlay**: on the day after a flag the portfolio holds 50 % of the benchmark ETF and 50 % cash at 0 %, else 100 %
  benchmark; no costs (the comparison is of the flags, not of a strategy).
* **Alarm quality** (added 21 Dec 2026, frozen like the rest): an *alarm* is a day the flag turns on. It is a *hit* when
  the benchmark closes at least 5 % below the alarm day's close within the next 21 trading days, a *false alarm* when
  it does not, and *pending* while fewer than 21 days follow it. Reported per flag: alarms, hits, false alarms,
  hit rate (hits over decided alarms) and false alarms a year.
* **Read-outs** over the common window (forward = days from START): days flagged, flips per year, share of days the two
  agree, and worst fall and volatility of each overlay against buy-and-hold. Judged on explainability first: if the plain
  rule keeps up on worst fall with fewer flips, it wins.

Shadow only: nothing here feeds the regime chip, the plan or any order.
"""
from __future__ import annotations

from datetime import date
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from app.foundation.models.entities import MacroIndicator, RegimeLabelHistory
from app.foundation.quant_metrics import annualised_volatility, max_drawdown

START = date(2026, 12, 14)
VIX_LEVEL = 25.0
DRAWDOWN_LEVEL = -0.10
PEAK_DAYS = 252
VIX_CARRY_DAYS = 5
OVERLAY_WEIGHT = 0.5
BEAR = "bear"
MIN_DAYS = 60
ALARM_FALL = 0.05
ALARM_HORIZON = 21


def rule_flags(bench: pd.Series, vix: pd.Series) -> pd.Series:
    """Boolean flag per benchmark day (ISO-string index) from the frozen rule."""
    bench = bench.dropna().astype(float)
    drawdown = bench / bench.rolling(PEAK_DAYS, min_periods=1).max() - 1
    v = vix.reindex(bench.index.union(vix.index)).sort_index().ffill(limit=VIX_CARRY_DAYS).reindex(bench.index)
    return ((v > VIX_LEVEL) | (drawdown < DRAWDOWN_LEVEL)).rename("rule")


def flips_per_year(flag: pd.Series) -> float | None:
    if len(flag) < 2:
        return None
    changes = int((flag.astype(int).diff().abs().dropna() > 0).sum())
    return changes / (len(flag) / 252)


def alarm_quality(bench: pd.Series, flag: pd.Series) -> dict[str, Any]:
    """Hit rate and false alarms a year of a flag: every day it turns on is an alarm (see the module docstring)."""
    f = flag.reindex(bench.index).fillna(False).astype(bool)
    closes = bench.astype(float).to_numpy()
    starts = [i for i in range(len(f)) if f.iloc[i] and (i == 0 or not f.iloc[i - 1])]
    hits = false = pending = 0
    for i in starts:
        window = closes[i + 1: i + 1 + ALARM_HORIZON]
        if len(window) and float(window.min()) <= closes[i] * (1 - ALARM_FALL):
            hits += 1
        elif len(window) < ALARM_HORIZON:
            pending += 1
        else:
            false += 1
    decided = hits + false
    years = len(f) / 252
    return {"alarms": len(starts), "hits": hits, "false_alarms": false, "pending": pending,
            "hit_rate": hits / decided if decided else None,
            "false_alarms_per_year": false / years if years else None}


def overlay_returns(bench: pd.Series, flag: pd.Series) -> pd.Series:
    """Next-day overlay returns; a flag seen at the close of d changes the holding on d+1."""
    ret = bench.pct_change()
    held = flag.shift(1)
    weight = np.where(held.fillna(False).astype(bool), OVERLAY_WEIGHT, 1.0)
    return (ret * weight).dropna()


def _stats(r: pd.Series) -> dict[str, Any]:
    vals = r.dropna().tolist()
    if len(vals) < 2:
        return {"days": len(vals), "max_drawdown": None, "ann_vol": None}
    return {"days": len(vals), "max_drawdown": float(max_drawdown(vals)["max_drawdown"]),
            "ann_vol": float(annualised_volatility(vals))}


def compare(bench: pd.Series, vix: pd.Series, labels: dict[str, str], start: date) -> dict[str, Any]:
    """Rule vs model over the days both flags exist, plus the same for the days from ``start``."""
    rule = rule_flags(bench, vix)
    model = pd.Series({d: lab == BEAR for d, lab in labels.items()}).reindex(rule.index).dropna().astype(bool)
    days = [str(d) for d in model.index if d in rule.index]
    out: dict[str, Any] = {"rule_flagged_now": bool(rule.iloc[-1]) if len(rule) else None,
                           "model_flagged_now": bool(model.iloc[-1]) if len(model) else None}
    if len(days) < MIN_DAYS:
        return {**out, "status": "collecting", "common_days": len(days)}
    b = bench.reindex(days).astype(float)
    r_flag, m_flag = rule.reindex(days), model.reindex(days)
    forward_days = [d for d in days if date.fromisoformat(d) >= start]

    def block(idx: list[str]) -> dict[str, Any]:
        if len(idx) < 2:
            return {"days": len(idx)}
        sub_b = b.reindex(idx)
        return {
            "days": len(idx),
            "rule": {"days_flagged": int(r_flag.reindex(idx).sum()), "flips_per_year": flips_per_year(r_flag.reindex(idx)),
                     "alarms": alarm_quality(sub_b, r_flag.reindex(idx)),
                     **{f"overlay_{k}": v for k, v in _stats(overlay_returns(sub_b, r_flag.reindex(idx))).items() if k != "days"}},
            "model": {"days_flagged": int(m_flag.reindex(idx).sum()), "flips_per_year": flips_per_year(m_flag.reindex(idx)),
                      "alarms": alarm_quality(sub_b, m_flag.reindex(idx)),
                      **{f"overlay_{k}": v for k, v in _stats(overlay_returns(sub_b, m_flag.reindex(idx))).items() if k != "days"}},
            "agreement": float((r_flag.reindex(idx) == m_flag.reindex(idx)).mean()),
            "buy_hold": _stats(sub_b.pct_change()),
        }

    return {**out, "status": "ok", "common_days": len(days), "common": block(days), "forward": block(forward_days)}


def compute(db: Session, bench: pd.Series) -> dict[str, Any]:
    bench = bench.dropna().astype(float)
    vix_rows = db.query(MacroIndicator).filter(MacroIndicator.name == "VIXCLS").all()
    vix = pd.Series({r.date.isoformat(): float(r.value) for r in vix_rows}, dtype=float).sort_index()
    labels = {r.as_of.isoformat(): r.label for r in db.query(RegimeLabelHistory).all()}
    base = {"start": START.isoformat(), "vix_level": VIX_LEVEL, "drawdown_level": DRAWDOWN_LEVEL,
            "overlay_weight": OVERLAY_WEIGHT}
    if len(bench) < PEAK_DAYS or vix.empty:
        return {**base, "status": "not_enough_data", "vix_days": len(vix)}
    return {**base, **compare(bench, vix, labels, START)}
