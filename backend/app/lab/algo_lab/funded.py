"""The funded promotion ledger over every running paper test (roadmap L-E2). Display only: it gates nothing.

Each entry of :data:`REGISTRY` is one candidate with a fixed share (``mass``) of one lifetime testing budget,
a fixed ``scale`` and a birth date. The registry is append-only: an entry is never edited, reused or removed
(``tests/test_funded_ledger.py`` pins it), and a changed rule is a new, funded entry. Only observations made on
or after the birth date count, so nothing seen before registration is in the evidence. The evidence itself is
recomputed on every read from the stored daily series, through :class:`PromotionLedger`.

Cost convention per family: ``signal`` = long-short day return minus half the stock spread on the weights traded;
``ladder`` = the paper sleeve's day excess over the benchmark as the ladder records it (paper fills, no tax);
``desk`` = net result of each closed paper trade less the market's own drift over the holding time, over notional.

The scales are set wide on purpose (ADR 0029 3b wants them at or above the 99.5th percentile of the absolute
score); the stored history is too short to measure that, so the page shows each row's clipped share.

A candidate passes at ``1 / (alpha * mass)`` = 800. That is a high bar on purpose: twelve weeks of daily paper
data cannot certify a small edge by any valid method (roadmap finding 1), so "unresolved" is the expected reading.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any, NamedTuple

from app.lab.algo_lab.eprocess import PromotionLedger

ALPHA = 0.05
MASS = 1 / 40
BORN = date(2026, 12, 28)

#: The pre-registrations the desk cells were funded under; a trade of another hash is not counted.
DESK_HASH = "86396b951089aa96007d6227bbfda59991be23b7b8b8ecd2975af6afa5c4a8cd"
EVENT_HASH = "81c99bd8493f7ba0f7caa25a7ca7b6acb72e235f85fafa8875302ea472ecae10"


class Funded(NamedTuple):
    key: str
    family: str
    scale: float
    rule_hash: str | None = None
    born: date = BORN
    mass: float = MASS


def _signal(name: str) -> Funded:
    return Funded(name, "signal", 0.03)


def _desk(cell: str, rule_hash: str) -> Funded:
    # A CFD's result is a small share of its notional; a knock-out or warrant premium can be lost whole.
    return Funded(cell, "desk", 0.03 if cell.endswith(":cfd") else 1.0, rule_hash)


REGISTRY: tuple[Funded, ...] = (
    *(_signal(n) for n in (
        "momentum_12_1", "momentum_without_largest_day", "residual_momentum", "high_52w_ratio", "steady_climb",
        "low_volatility", "short_term_reversal", "low_beta", "news_tone", "option_smirk", "ml_pooled_ridge",
    )),
    Funded("llm", "ladder", 0.03),
    Funded("rules", "ladder", 0.03),
    *(_desk(c, DESK_HASH) for c in (
        "index_momentum:knockout", "index_momentum:warrant", "owner_call:knockout", "owner_call:warrant",
        "index_momentum:cfd",
    )),
    *(_desk(c, EVENT_HASH) for c in (
        "ta_trend:cfd", "ta_band:cfd", "ta_rsi2:cfd", "hype_fade:cfd", "news_drift:cfd", "owner_call:cfd",
        "strong_event:cfd", "strong_day:cfd",
    )),
)


def funded_ledger(observations: Mapping[str, Sequence[tuple[str, date, float]]]) -> dict[str, Any]:
    """``{key: [(event_key, day, net_return), ...]}`` in time order; days before a candidate was born are dropped."""
    ledger = PromotionLedger(alpha=ALPHA)
    rows: list[dict[str, Any]] = []
    for c in REGISTRY:
        ledger.register(c.key, c.mass, c.scale)
        for event_key, day, value in observations.get(c.key, ()):
            if day >= c.born:
                ledger.observe(c.key, event_key, value)
    state = ledger.to_dict()["candidates"]
    for c in REGISTRY:
        s = state[c.key]  # type: ignore[index]
        rows.append({
            "key": c.key, "family": c.family, "born": c.born.isoformat(), "observations": s["n_obs"],
            "evidence": s["evidence"], "needed": s["threshold"], "passed": s["crossed_at"] is not None,
            "clipped_fraction": s["clipped_fraction"],
        })
    return {"alpha": ALPHA, "born": BORN.isoformat(), "spent": ledger.spent, "rows": rows}
