"""One e-BH over every stopped e-process, plus a shrinkage diagnostic (roadmap A6).

The forward lab, the capital ladder and (later) the paper cells each run their
own anytime-valid test. Read separately, each looks fine; read together the
owner has looked at K things. An e-process is valid at any stopping time (Ville),
so the value it has *today* is a legal e-value, and e-BH (Wang & Ramdas 2022)
controls the false-discovery rate across all K under any dependence.

The shrinkage diagnostic is the James-Stein / Efron view of the same pool: the
best-looking effects are partly luck, so it shows how far each would be pulled
toward the group mean. It is a diagnostic only and gates nothing.
"""
from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

#: Same level as the forward lab's own e-BH (`forward_lab.robustness.ALPHA`); not imported, because
#: `algo_lab` importing `forward_lab` closes a package import cycle.
ALPHA = 0.01
MIN_FOR_SHRINKAGE = 4


def _e_bh(e: Mapping[str, float], alpha: float) -> set[str]:
    """e-BH (Wang & Ramdas 2022): reject the k* largest, k* = max k with e_(k) >= K / (alpha k)."""
    ranked = sorted(e.items(), key=lambda kv: -kv[1])
    accepted = 0
    for k, (_name, value) in enumerate(ranked, start=1):
        if value >= len(e) / (alpha * k):
            accepted = k
    return {name for name, _ in ranked[:accepted]}


def pooled_e_bh(
    families: Mapping[str, Mapping[str, float]], alpha: float = ALPHA
) -> dict[str, Any]:
    """Pool ``{family: {name: e_value}}`` into one e-BH. Non-finite e-values count as 1 (no evidence)."""
    flat: dict[str, float] = {}
    for fam, items in families.items():
        for name, value in items.items():
            v = float(value)
            flat[f"{fam}/{name}"] = v if math.isfinite(v) and v > 0 else 1.0
    k_total = len(flat)
    rejected = _e_bh(flat, alpha) if k_total else set()
    ranked = sorted(flat.items(), key=lambda kv: -kv[1])
    rows = [
        {
            "key": key, "family": key.split("/", 1)[0], "name": key.split("/", 1)[1],
            "e_value": value, "rank": rank,
            # the e-value this rank needs to be rejected on its own
            "needed": k_total / (alpha * rank),
            "rejected": key in rejected,
        }
        for rank, (key, value) in enumerate(ranked, start=1)
    ]
    return {"alpha": alpha, "k": k_total, "rejected": len(rejected), "rows": rows}


def shrinkage_diagnostic(effects: Sequence[float], ses: Sequence[float]) -> dict[str, Any] | None:
    """James-Stein shrinkage of K estimated effects toward their mean; ``None`` for fewer than 4.

    Uses the average squared standard error as sigma^2 (the equal-variance form),
    factor ``max(0, 1 - (K-3) sigma^2 / sum((x - mean)^2))``.
    """
    k = len(effects)
    if k < MIN_FOR_SHRINKAGE or len(ses) != k:
        return None
    mean = sum(effects) / k
    spread = sum((x - mean) ** 2 for x in effects)
    sigma2 = sum(s * s for s in ses) / k
    factor = 0.0 if spread <= 0 else max(0.0, 1.0 - (k - 3) * sigma2 / spread)
    return {
        "k": k,
        "grand_mean": mean,
        "factor": factor,
        "shrunk": [mean + factor * (x - mean) for x in effects],
    }
