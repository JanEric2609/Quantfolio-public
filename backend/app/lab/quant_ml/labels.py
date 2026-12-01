"""The label Discover's pooled model trains on: the vol-scaled cross-sectional
forward return (ADR 0015 ruling #24).

The per-ticker classification labels (fixed horizon, triple barrier,
meta-labels) were removed on 2026-12-01 with the per-ticker pipeline: every
such model had been rejected (kappa <= 0) and nothing called them.
"""
from __future__ import annotations

import pandas as pd


def vol_scaled_forward_return(
    price_panel: pd.DataFrame,
    horizon: int = 20,
    vol_window: int = 60,
) -> pd.DataFrame:
    """Forward ``horizon``-day return per symbol, scaled by trailing realized vol.

    ADR 0015 ruling #24: "Prediction target: forward volatility-scaled
    return, cross-sectional." Unlike a single-ticker
    classification label, this operates on a (date x symbol) panel and returns a continuous
    cross-sectional target: ``forward_return / trailing_realized_vol``, so a
    symbol's label is comparable against every other symbol's on the same
    date regardless of that symbol's own volatility regime.

    Args:
        price_panel: (date x symbol) close prices, chronologically sorted.
        horizon: Forward look-ahead window in rows (trading days).
        vol_window: Trailing window (rows) used to estimate realized
            volatility of daily returns, annualisation-free (this is a
            scaling factor, not a reported risk metric).

    Returns:
        (date x symbol) DataFrame of the scaled label. The last ``horizon``
        rows and first ``vol_window`` rows are NaN (no forward return / not
        enough trailing history yet) -- callers must drop or mask these
        before fitting, exactly like any lookahead-bounded label.
    """
    daily_returns = price_panel.pct_change(fill_method=None)
    trailing_vol = daily_returns.rolling(window=vol_window, min_periods=vol_window).std()
    forward_return = price_panel.shift(-horizon) / price_panel - 1.0
    safe_vol = trailing_vol.replace(0.0, pd.NA)
    return forward_return / safe_vol
