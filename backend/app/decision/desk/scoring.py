"""Per-cell scorecard: bootstrap, placebo, Holm and the pass flag (ADR 0027, plan section 6)."""
from __future__ import annotations

import math
import statistics
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

import numpy as np
from scipy.stats import norm
from sqlalchemy.orm import Session

from app.foundation.models.entities import DeskPosition
from app.foundation.quant_metrics import min_track_record_length

from . import prereg

BOOTSTRAP_DRAWS = prereg.SPEC["bootstrap"]["draws"]
BOOTSTRAP_SEED = prereg.SPEC["bootstrap"]["seed"]
PLACEBO_DRAWS = prereg.SPEC["placebo"]["draws"]
PLACEBO_SEED = prereg.SPEC["placebo"]["seed"]
N_MIN = prereg.SPEC["n_min"]
ALPHA = 0.05
#: Share of a cell's trades that may lack the underlying move (``prereg.SPEC["placebo"]["missing_move"]``).
MAX_MISSING_MOVE = 0.10
#: Below these, a Sharpe or a trade rate is noise and no "years to certify" is shown.
OUTLOOK_MIN_N = 10
OUTLOOK_MIN_DAYS = 28
#: Long-run yearly rise assumed for the market a cell trades (roadmap L-E12): a long position earns it without skill.
DRIFT_PER_YEAR = 0.07


@dataclass(frozen=True)
class Trade:
    day: str
    net: float
    notional: float
    leverage: float
    move: float | None  # underlying move signed in the taken direction; None when it was not recorded
    cost: float  # fees plus the spread paid, EUR
    would_take_live: bool = False
    liquid: bool = False
    drift: float = 0.0  # EUR the market's usual rise alone would have paid (negative for a short)


def _bootstrap_p(trades: list[Trade]) -> float:
    """One-sided p that mean net <= 0: resample trading days with replacement."""
    days: dict[str, list[float]] = {}
    for t in trades:
        days.setdefault(t.day, []).append(t.net)
    groups = list(days.values())
    sums = np.array([sum(g) for g in groups])
    counts = np.array([len(g) for g in groups])
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    idx = rng.integers(0, len(groups), size=(BOOTSTRAP_DRAWS, len(groups)))
    means = sums[idx].sum(axis=1) / counts[idx].sum(axis=1)
    return float((means <= 0).mean())


def _placebo_means(trades: list[Trade]) -> np.ndarray:
    real = np.array([t.net for t in trades])
    flipped = np.array([-t.leverage * (t.move or 0.0) * t.notional - t.cost for t in trades])
    rng = np.random.default_rng(PLACEBO_SEED)
    keep = rng.random((PLACEBO_DRAWS, len(trades))) < 0.5
    return np.where(keep, real, flipped).mean(axis=1)


def holm(pvalues: dict[str, float]) -> dict[str, float]:
    order = sorted(pvalues, key=lambda k: pvalues[k])
    m, running, out = len(order), 0.0, {}
    for i, key in enumerate(order):
        running = max(running, min(1.0, (m - i) * pvalues[key]))
        out[key] = running
    return out


def score_cell(trades: list[Trade]) -> dict[str, Any]:
    n = len(trades)
    base: dict[str, Any] = {"n": n, "n_min": N_MIN, "mean_net": None, "hit_rate": None, "median_cost_share": None,
                            "p": 1.0, "placebo_percentile": None, "placebo_p95": None, "mean_ex_drift": None}
    if n == 0:
        return base
    nets = [t.net for t in trades]
    base.update(
        mean_net=statistics.fmean(nets), hit_rate=sum(1 for x in nets if x > 0) / n,
        median_cost_share=statistics.median(t.cost / t.notional for t in trades if t.notional > 0) if any(
            t.notional > 0 for t in trades) else None,
        total_net=sum(nets),
        # Read beside the mean, not part of the registered pass rule: what is left once the market's own rise is taken out.
        mean_ex_drift=statistics.fmean(t.net - t.drift for t in trades),
    )
    base["missing_move"] = sum(1 for t in trades if t.move is None)
    if n >= N_MIN:
        base["p"] = _bootstrap_p(trades)
        if base["missing_move"] > MAX_MISSING_MOVE * n:
            # Too many trades without the underlying move: no placebo, so the cell cannot pass.
            return base
        # Without the move the opposite-direction result would be just -cost, an easy bar: those trades
        # are left out of the placebo and of the mean it is compared with (pre-registered, "missing_move").
        known = [t for t in trades if t.move is not None]
        means = _placebo_means(known)
        base["placebo_mean_net"] = statistics.fmean(t.net for t in known)
        base["placebo_p95"] = float(np.percentile(means, 95))
        base["placebo_percentile"] = float((means < base["placebo_mean_net"]).mean() * 100)
    return base


def outlook(trades: list[Trade], family: int, elapsed_days: float) -> dict[str, Any]:
    """How far a cell is from a certifiable result, at the mean and spread it shows now (roadmap L-E11).

    ``trades_needed`` is the minimum track-record length (Bailey and Lopez de Prado) at the Bonferroni level
    ``ALPHA / family``, the first Holm step, and never below ``N_MIN``. ``min_mean_eur`` is the smallest mean net
    per trade that the current number of trades (at least ``N_MIN``) could tell apart from zero. Both are normal
    approximations for reading only: the pass rule stays the registered bootstrap, Holm and placebo.
    """
    out: dict[str, Any] = {"trades_needed": None, "years_left": None, "min_mean_eur": None}
    n = len(trades)
    nets = [t.net for t in trades]
    sd = statistics.stdev(nets) if n >= OUTLOOK_MIN_N else 0.0
    if sd <= 0:
        return out
    level = ALPHA / max(family, 1)
    out["min_mean_eur"] = float(norm.ppf(1 - level)) * sd / math.sqrt(max(n, N_MIN))
    need = min_track_record_length(nets, confidence=1 - level)
    if not math.isfinite(need):
        return out  # the mean is at or below zero: never, at this rate
    out["trades_needed"] = max(N_MIN, math.ceil(need))
    if elapsed_days >= OUTLOOK_MIN_DAYS:
        per_year = n / (elapsed_days / 365.25)
        out["years_left"] = max(0, out["trades_needed"] - n) / per_year
    return out


def _utc(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def _trade(p: DeskPosition) -> Trade | None:
    size = p.units if p.units is not None else p.quantity  # a CFD has a fractional quantity
    if p.net_eur is None or p.entry_at is None or size is None or p.entry_price is None:
        return None
    notional = float(p.entry_price) * float(size)
    spread_cost = float(p.spread_pct or 0) * notional
    cost = float((p.entry_fee or 0) + (p.exit_fee or 0)) + spread_cost
    held_years = 0.0
    if p.exit_at is not None:
        held_years = max(0.0, (_utc(p.exit_at) - _utc(p.entry_at)).total_seconds() / 86400 / 365.25)
    sign = -1.0 if p.direction == "short" else 1.0
    return Trade(
        drift=sign * float(p.leverage_or_omega or 0) * notional * DRIFT_PER_YEAR * held_years,
        day=p.entry_at.date().isoformat(), net=float(p.net_eur), notional=notional,
        leverage=float(p.leverage_or_omega or 0),
        move=None if p.underlying_move is None else float(p.underlying_move), cost=cost,
        would_take_live=bool(p.would_take_live), liquid=bool(p.liquid),
    )


def closed_returns(db: Session) -> dict[str, list[tuple[str, date, float, str]]]:
    """Per cell, every closed paper trade as ``(id, entry day, (net - drift) / notional, prereg hash)``, oldest exit first.

    The funded ledger (roadmap L-E2) reads this; it changes no scorecard.
    """
    out: dict[str, list[tuple[str, date, float, str]]] = {}
    rows = (db.query(DeskPosition).filter(DeskPosition.mode == "paper", DeskPosition.status == "closed")
            .order_by(DeskPosition.exit_at, DeskPosition.id).all())
    for p in rows:
        t = _trade(p)
        if p.signal == "external" or t is None or p.entry_at is None or t.notional <= 0:
            continue
        out.setdefault(p.cell, []).append((p.id, p.entry_at.date(), (t.net - t.drift) / t.notional, p.prereg_hash or ""))
    return out


def scorecard(db: Session) -> dict[str, Any]:
    return _scorecard(db, prereg.registered_at(db), prereg.CELLS, prereg.PREREG_HASH, None)


def _scorecard(db: Session, reg_at, cell_names, spec_hash: str, only_hash: str | None) -> dict[str, Any]:
    cells: dict[str, list[Trade]] = {c: [] for c in cell_names}
    external = 0
    if reg_at is not None:
        rows = db.query(DeskPosition).filter(DeskPosition.mode == "paper", DeskPosition.status == "closed").all()
        for p in rows:
            entry = p.entry_at if p.entry_at is None or p.entry_at.tzinfo else p.entry_at.replace(tzinfo=UTC)
            if entry is None or entry <= reg_at:
                continue
            if p.signal == "external":
                external += 1
            elif p.cell in cells and (only_hash is None or p.prereg_hash == only_hash) and (t := _trade(p)):
                cells[p.cell].append(t)
    scored = {c: score_cell(t) for c, t in cells.items()}
    adjusted = holm({c: s["p"] for c, s in scored.items()})
    elapsed = 0.0 if reg_at is None else (
        datetime.now(UTC) - (reg_at if reg_at.tzinfo else reg_at.replace(tzinfo=UTC))).total_seconds() / 86400
    for c, s in scored.items():
        s.update(outlook(cells[c], len(cell_names), elapsed))
        s["p_holm"] = adjusted[c]
        mean = s["mean_net"]
        s["passes"] = bool(
            s["n"] >= N_MIN and mean is not None and mean > 0 and adjusted[c] < ALPHA
            and s["placebo_p95"] is not None and s["placebo_mean_net"] > s["placebo_p95"]
        )
        trades = cells[c]
        s["split"] = {
            "liquid": _split(trades, lambda t: t.liquid), "other": _split(trades, lambda t: not t.liquid),
            "would_take_live": _split(trades, lambda t: t.would_take_live),
        }
    return {
        "prereg_hash": spec_hash, "registered_at": reg_at.isoformat() if reg_at else None,
        "n_min": N_MIN, "cells": scored, "external_closed": external,
        "estimate": True, "not_tax_advice": True,
    }


def _split(trades: list[Trade], pick) -> dict[str, Any]:
    sel = [t for t in trades if pick(t)]
    return {"n": len(sel), "mean_net": statistics.fmean(t.net for t in sel) if sel else None}

