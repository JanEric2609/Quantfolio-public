"""Planted-signal control (roadmap L-E7): inject a known edge and see how often each gate adopts it.

Each gate's own code runs on made-up Gaussian noise plus an edge of known strength. ``t`` is the t-statistic the
edge has on the gate's own sample, so the levels are comparable. ``t = 0`` gives the false adoption rate, the other
levels the share of true edges a gate finds; one minus that is the price paid in missed edges. No database, no
network, fixed seed. Usage: ``python scripts/planted_signal_control.py [--draws 1000]``.
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.decision.advisor.promotion import HORIZON_DAYS, POCOCK_NOMINAL_ALPHA  # noqa: E402
from app.decision.desk import prereg_events, scoring  # noqa: E402
from app.decision.graduation.ladder import e_processes, lagged_sigma  # noqa: E402
from app.foundation.capital_ladder import thresholds  # noqa: E402
from app.foundation.quant_metrics import diebold_mariano_nonoverlapping  # noqa: E402
from app.lab.forward_lab import robustness  # noqa: E402
from app.lab.forward_lab.signals import SIGNAL_NAMES  # noqa: E402

LEVELS = (0.0, 1.5, 2.5, 4.0)
DESK_TRADES = 100
DAYS = 252
SEED = 20261223


def desk_trial(rng: np.random.Generator, t: float) -> dict[str, bool]:
    """One event-desk cell with 100 trades; the other seven cells count with p = 1, as registered."""
    cost, leverage, notional = 0.05, 5.0, 100.0
    nets = t / math.sqrt(DESK_TRADES) + rng.standard_normal(DESK_TRADES)
    trades = [scoring.Trade(day=f"d{i}", net=float(x), notional=notional, leverage=leverage,
                            move=float((x + cost) / (leverage * notional)), cost=cost) for i, x in enumerate(nets)]
    s = scoring.score_cell(trades)
    family = {c: 1.0 for c in prereg_events.EVENT_CELLS}
    family[prereg_events.EVENT_CELLS[0]] = s["p"]
    checks = {
        "mean above zero": s["mean_net"] > 0,
        "Holm-adjusted p": scoring.holm(family)[prereg_events.EVENT_CELLS[0]] < scoring.ALPHA,
        "beats placebo": s["placebo_p95"] is not None and s["placebo_mean_net"] > s["placebo_p95"],
    }
    return {"adopted": all(checks.values()), **checks}


def forward_trial(rng: np.random.Generator, t: float) -> dict[str, bool]:
    """One forward-lab signal over a year; the others show nothing (e = 1). Values are long-short returns."""
    values = 0.01 * (t / math.sqrt(DAYS) + rng.standard_normal(DAYS))
    family = {name: 1.0 for name in SIGNAL_NAMES}
    family[SIGNAL_NAMES[0]] = robustness.e_values(values)[0]
    return {"adopted": SIGNAL_NAMES[0] in robustness.e_bh(family)}


def ladder_trial(rng: np.random.Generator, t: float) -> dict[str, bool]:
    """A ladder candidate's daily excess over MSCI World for a year; 'earned' on any day counts."""
    x = 0.005 * (t / math.sqrt(DAYS) + rng.standard_normal(DAYS))
    skill, _harm = e_processes(x, lagged_sigma(x))
    return {"adopted": bool(skill.max() >= thresholds("llm", 1)[0])}


def advisor_trial(rng: np.random.Generator, t: float) -> dict[str, bool]:
    """One promotion look after a year: paired forecast-loss differences, ``HORIZON_DAYS`` apart."""
    positions = list(range(0, DAYS, HORIZON_DAYS))
    d = t / math.sqrt(len(positions)) + rng.standard_normal(len(positions))
    p = diebold_mariano_nonoverlapping(d.tolist(), h=HORIZON_DAYS, positions=positions)["p_value"]
    return {"adopted": p is not None and p < POCOCK_NOMINAL_ALPHA}


GATES = {
    "desk cell (100 trades)": desk_trial,
    "forward-lab signal (1 year)": forward_trial,
    "ladder candidate (1 year)": ladder_trial,
    "advisor promotion (one look, 1 year)": advisor_trial,
}


def run(draws: int, gates: dict = GATES, levels: tuple[float, ...] = LEVELS) -> dict[str, dict[float, dict[str, float]]]:
    """Gate -> t level -> share adopted and share passing each criterion."""
    out: dict[str, dict[float, dict[str, float]]] = {}
    for name, trial in gates.items():
        out[name] = {}
        for t in levels:
            rng = np.random.default_rng(SEED)  # the same noise at every level, so levels differ by the edge only
            rows = [trial(rng, t) for _ in range(draws)]
            out[name][t] = {k: sum(r[k] for r in rows) / draws for k in rows[0]}
    return out


def render(result: dict[str, dict[float, dict[str, float]]]) -> str:
    levels = list(next(iter(result.values())))
    lines = ["| gate | check | " + " | ".join(f"t = {t:g}" for t in levels) + " |",
             "|---|---|" + "---|" * len(levels)]
    for gate, by_level in result.items():
        for check in by_level[levels[0]]:
            shares = " | ".join(f"{by_level[t][check] * 100:.0f} %" for t in levels)
            lines.append(f"| {gate} | {check} | {shares} |")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--draws", type=int, default=1000)
    print(render(run(parser.parse_args().draws)))


if __name__ == "__main__":
    main()
