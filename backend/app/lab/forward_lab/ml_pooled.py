"""The pooled ridge model as a forward-lab signal (shadow only).

``lab.quant_lab.pooled_ml`` is gated on a backward, purged walk-forward test; a
model that fails the gate is never served, so it never builds a live record
either. This scores the pre-registered *ridge* (the reference model of that spec,
no new tuning) every night on the MSCI World panel, fitted only on rows whose
20-day label was fully known by ``as_of``, so the forward lab can show whether the
combination adds anything to its single-feature signals before anything is
promoted. Nothing here feeds Discover, a pick or a trade.
"""
from __future__ import annotations

import logging

import numpy as np
import pandas as pd

from app.lab.quant_lab import pooled_ml as pooled

logger = logging.getLogger(__name__)

#: Fewer labelled rows than this and the ridge is not fitted (about 100 dates of 30 names).
MIN_TRAIN_ROWS = 3000


def scores(panel: pd.DataFrame, real: pd.DataFrame, as_of: str) -> dict[str, float]:
    """Ridge score per name on *as_of* (higher = predicted to do better); {} when not computable."""
    try:
        # The panel carries a missing close forward (a few days) for the covariance;
        # here a carried close would count as a session with a zero return in the
        # features and the label, so only real bars are used.
        close = panel.loc[:as_of].where(real.loc[:as_of]).dropna(axis=1, how="all")
        frame = pooled.long_frame(close)  # labels NaN in the last HORIZON rows: those rows drop out
        if len(frame) < MIN_TRAIN_ROWS:
            return {}
        model = pooled.build_model("ridge").fit(frame[list(pooled.FEATURES)], frame["label"])
        raw = pooled.latest_raw_features(close)
        if raw.empty:
            return {}
        raw = raw[raw["as_of"].astype(str).str[:10] == as_of]
        raw = raw.loc[[s for s in raw.index if bool(real.at[as_of, s])]]
        if len(raw) < pooled.MIN_CROSS_SECTION:
            return {}
        ranked = raw[list(pooled.FEATURES)].astype(float).rank(pct=True) - 0.5
        pred = pd.Series(model.predict(ranked), index=raw.index)
        return {str(k): float(v) for k, v in pred.items() if pd.notna(v)}
    except (ValueError, KeyError, TypeError, np.linalg.LinAlgError):  # a shadow signal must not stop the night
        logger.warning("forward_lab: pooled ridge signal failed", exc_info=True)
        return {}
