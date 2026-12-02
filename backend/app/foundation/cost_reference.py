"""Measured half-spreads (TAQ) next to the one table every cost estimate reads.

:data:`app.foundation.broker_fees.HALF_SPREAD_BPS` is the single half-spread table (paper-trade check, lab
backtests, satellite study, tax-cockpit harvest) and carries a "re-check against real spreads" note. This module is
that re-check: it reads the one-off TAQ Intraday Indicators extract (:mod:`wrds_research_loader`) and reports what
US names actually cost, per bucket, against the table. It changes nothing by itself; a different table value is a
deliberate change in ``broker_fees`` (shown old-next-to-new, per the shared-core plan), so the kernel stays the one
owner of the number and TAQ stays evidence.

Scope caveat the report repeats: TAQ is US consolidated trading. It validates the US stock bucket and US index
ETFs (the desk's SPY/QQQ underlyings); it says nothing about a German ETF on gettex or a Trading 212 CFD quote.
"""
from __future__ import annotations

from typing import Any

import pandas as pd

from app.foundation.broker_fees import HALF_SPREAD_BPS
from app.foundation.data_engineering.wrds_research_loader import read_wrds_research

_TO_BPS = {"pct": 100.0, "fraction": 10_000.0, "bps": 1.0}


def half_spread_bps_by_symbol(
    *, since: str | None = None, until: str | None = None, symbols: list[str] | None = None,
) -> pd.Series:
    """Median daily half effective spread per symbol, in basis points (effective spread / 2).

    The effective spread is twice the distance between the trade price and the quote midpoint, so half of it is
    what one side pays. Falls back to the quoted spread when the effective column is missing or entirely blank.
    """
    frame = read_wrds_research("taq_spreads", since=since, until=until, symbols=symbols)
    if frame.empty:
        return pd.Series(dtype=float)
    column = next(
        (c for c in ("effective_spread", "quoted_spread") if c in frame.columns and frame[c].notna().any()), None,
    )
    if column is None:
        return pd.Series(dtype=float)
    frame = frame.dropna(subset=[column])
    scale = frame["spread_unit"].map(lambda u: _TO_BPS[u])
    frame = frame.assign(half_bps=frame[column] * scale / 2.0)
    return pd.Series(frame.groupby("symbol")["half_bps"].median()).sort_index()


def compare_with_table(
    etf_symbols: list[str], stock_symbols: list[str], *, since: str | None = None, until: str | None = None,
) -> dict[str, Any]:
    """Measured median half-spread per bucket against ``HALF_SPREAD_BPS``; the caller names the buckets."""
    per_symbol = half_spread_bps_by_symbol(since=since, until=until)
    out: dict[str, Any] = {"table_bps": dict(HALF_SPREAD_BPS), "scope": "US consolidated trading only", "estimate": True}
    loaded: Any = read_wrds_research("taq_spreads", since=since, until=until)
    days: Any = loaded["date"] if "date" in loaded.columns else []
    if len(days):  # the evidence says how old it is: the legacy table ends in 2014
        out["sample_window"] = {"first_day": str(days.min().date()), "last_day": str(days.max().date())}
    for kind, names in (("etf", etf_symbols), ("stock", stock_symbols)):
        got = per_symbol.reindex([n.upper() for n in names]).dropna()
        out[kind] = {
            "n_symbols": len(got),
            "measured_median_bps": float(got.median()) if len(got) else None,
            "measured_p90_bps": float(got.quantile(0.9)) if len(got) else None,
            "table_bps": HALF_SPREAD_BPS[kind],
            "table_over_measured": (HALF_SPREAD_BPS[kind] / float(got.median())) if len(got) and got.median() > 0 else None,
        }
    return out
