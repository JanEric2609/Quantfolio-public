"""Performance metrics for the headless engine: a re-export of the one canonical set.

This module used to carry a hand-copied duplicate of ``foundation/quant_metrics.py`` (shared-core audit
2026-11-30). The copy had already drifted: a flat equity curve reported a drawdown duration equal to its length
here and 0 in the canonical module. Every metric now comes from :mod:`app.foundation.quant_metrics`, so the paper
engine, the API and the verification pages cannot disagree. Add or change a metric there, never here.
"""
from __future__ import annotations

from app.foundation.quant_metrics import (
    alpha,
    annualised_return,
    annualised_volatility,
    beta,
    calmar_ratio,
    downside_deviation,
    kurtosis,
    max_drawdown,
    r_squared,
    sharpe_ratio,
    sharpe_standard_error,
    skewness,
    sortino_ratio,
    treynor_ratio,
)

__all__ = [
    "alpha",
    "annualised_return",
    "annualised_volatility",
    "beta",
    "calmar_ratio",
    "downside_deviation",
    "kurtosis",
    "max_drawdown",
    "r_squared",
    "sharpe_ratio",
    "sharpe_standard_error",
    "skewness",
    "sortino_ratio",
    "treynor_ratio",
]
