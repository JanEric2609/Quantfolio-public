"""Two measurements from the 2026-12-07 research scan; shadow only, nothing here feeds a pick, a trade or an alert.

1. **Does the news tone merely follow the price?** (arXiv 2611.10414, 2611.22177, 2612.04972: web news and LLM
   readers often agree with a move that already happened.) For every night with enough rated names, the
   cross-sectional rank correlation of the tone with the stock's return over the five days *before* the reading
   (the "follow" part), with the return over the next day and next five days (the "predict" part), and the same
   forward correlation after the tone's rank is stripped of the prior move (``resid``). A tone that is mostly
   trend-following shows a high ``ic_past`` and a forward IC that vanishes in ``resid``. Tones are written the
   same morning they are read, so memorised outcomes cannot enter (``news_tone.py``); this checks timing, not memory.
2. **A dispersion shadow signal for crash_guard** (arXiv 2611.41833, "Two Faces of Financial Chaos": dispersion
   among stocks moves while the VIX stays calm). Score = 21-day mean of the cross-sectional standard deviation of
   daily stock returns over the MSCI World panel. Judged against the benchmark's worst fall over the next 21 days,
   next to the plain 21-day realised volatility of the benchmark as baseline. Descriptive over the stored panel
   (about three years of closes); only days from ``START`` on with a complete 21-day outcome count as forward.

Pure functions plus :func:`compute`, called by the nightly run with the panel it already loaded.
"""
from __future__ import annotations

from datetime import date
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from app.foundation.models.entities import NewsToneScore
from app.lab.forward_lab import etf_rules, news_reaction, regime_rule

KEY = "forward_lab_scan_checks_json"
MIN_NAMES = 30
PAST_DAYS = 5
HORIZONS = (1, 5)
WINDOW = 21
#: Daily stock returns beyond this are bad prints, not dispersion (same clip as the lab's portfolios).
RETURN_CLIP = 0.4
MIN_PAIRS = 20


def _spearman(a: pd.Series, b: pd.Series) -> float | None:
    both = pd.concat([a, b], axis=1).dropna()
    if len(both) < MIN_NAMES:
        return None
    ra, rb = both.iloc[:, 0].rank(), both.iloc[:, 1].rank()
    if ra.std() == 0 or rb.std() == 0:
        return None
    return float(np.corrcoef(ra, rb)[0, 1])


def _residual_rank(y: pd.Series, x: pd.Series) -> pd.Series:
    """Rank of *y* with its linear dependence on the rank of *x* removed (cross-section)."""
    both = pd.concat([y, x], axis=1).dropna()
    ry, rx = both.iloc[:, 0].rank(), both.iloc[:, 1].rank()
    if rx.std() == 0:
        return ry
    slope = float(np.cov(ry, rx)[0, 1] / rx.var())
    return ry - slope * rx


def _summ(values: list[float]) -> dict[str, Any]:
    arr = np.asarray(values, dtype=float)
    n = int(arr.size)
    if n < 2:
        return {"mean": float(arr.mean()) if n else None, "t": None, "n": n}
    sd = float(arr.std(ddof=1))
    return {"mean": float(arr.mean()), "t": float(arr.mean() / (sd / np.sqrt(n))) if sd > 0 else None, "n": n}


def news_follow_check(tones: dict[date, dict[str, float]], panel: pd.DataFrame) -> dict[str, Any]:
    """Tone-vs-price timing, nightly cross-sectional rank ICs averaged over nights (see module doc)."""
    days = list(panel.index)
    stamps = [date.fromisoformat(str(d)) for d in days]
    past: list[float] = []
    fwd: dict[int, list[float]] = {h: [] for h in HORIZONS}
    resid: dict[int, list[float]] = {h: [] for h in HORIZONS}
    agree: list[float] = []
    for night, tone_map in sorted(tones.items()):
        before = [i for i, s in enumerate(stamps) if s < night]
        if not before:
            continue
        i0 = before[-1]
        if i0 < PAST_DAYS:
            continue
        tone = pd.Series(tone_map, dtype=float)
        base = panel.iloc[i0]
        past_ret = base / panel.iloc[i0 - PAST_DAYS] - 1.0
        ic_past = _spearman(tone, past_ret)
        if ic_past is None:
            continue
        past.append(ic_past)
        both = pd.concat([tone, past_ret], axis=1).dropna()
        nonzero = both[(both.iloc[:, 0] != 0) & (both.iloc[:, 1] != 0)]
        if len(nonzero):
            agree.append(float((np.sign(nonzero.iloc[:, 0]) == np.sign(nonzero.iloc[:, 1])).mean()))
        res = _residual_rank(tone, past_ret)
        for h in HORIZONS:
            if i0 + h >= len(days):
                continue
            future = (panel.iloc[i0 + h] / base - 1.0).clip(-RETURN_CLIP, RETURN_CLIP)
            ic = _spearman(tone, future)
            if ic is not None:
                fwd[h].append(ic)
            ic_res = _spearman(res, future)
            if ic_res is not None:
                resid[h].append(ic_res)
    return {
        "nights": len(past),
        "ic_past": _summ(past),
        "sign_agreement": float(np.mean(agree)) if agree else None,
        "forward": {str(h): _summ(fwd[h]) for h in HORIZONS},
        "resid": {str(h): _summ(resid[h]) for h in HORIZONS},
        "reading": (
            "ic_past is how much the tone agrees with the five days before it was read; resid is the forward "
            "correlation left after that is removed. High ic_past with resid near zero means the reader follows the market."
        ),
    }


def dispersion_series(panel: pd.DataFrame, real: pd.DataFrame) -> pd.Series:
    """21-day mean of the cross-sectional standard deviation of daily stock returns (real bars only)."""
    rets = panel.pct_change(fill_method=None).clip(-RETURN_CLIP, RETURN_CLIP)
    ok = real & real.shift(1, fill_value=False)
    daily = pd.Series(rets.where(ok).std(axis=1, ddof=1))
    daily = daily.where(ok.sum(axis=1) >= MIN_NAMES)
    return pd.Series(daily.rolling(WINDOW, min_periods=WINDOW).mean())


def forward_drawdown(bench: pd.Series, window: int = WINDOW) -> pd.Series:
    """Worst close in the next *window* days relative to today's close (<= 0); NaN where the window is incomplete."""
    values = bench.to_numpy(dtype=float)
    out = np.full(len(values), np.nan)
    for i in range(len(values) - window):
        out[i] = min(0.0, float(np.nanmin(values[i + 1 : i + 1 + window]) / values[i] - 1.0))
    return pd.Series(out, index=bench.index)


def _rank_corr(a: pd.Series, b: pd.Series) -> float | None:
    """Rank correlation, or None when either side is constant or the result is not finite (never NaN)."""
    ra, rb = a.rank(), b.rank()
    if ra.std() == 0 or rb.std() == 0:
        return None
    r = float(np.corrcoef(ra, rb)[0, 1])
    return r if np.isfinite(r) else None


def _ts_ic(score: pd.Series, outcome: pd.Series) -> dict[str, Any]:
    """Rank correlation of score with the (negative) outcome, so that + means 'high score precedes a fall'."""
    both = pd.concat([score, -outcome], axis=1).dropna()
    n = len(both)
    if n < MIN_PAIRS:
        return {"ic": None, "n": n, "n_eff": n // WINDOW}
    return {"ic": _rank_corr(both.iloc[:, 0], both.iloc[:, 1]), "n": n, "n_eff": n // WINDOW}


def dispersion_check(panel: pd.DataFrame, real: pd.DataFrame, bench: pd.Series, start: date) -> dict[str, Any]:
    disp = dispersion_series(panel, real)
    vol = pd.Series(bench.pct_change(fill_method=None).rolling(WINDOW, min_periods=WINDOW).std())
    dd = forward_drawdown(bench)
    stamps = pd.Series([date.fromisoformat(str(d)) for d in panel.index], index=panel.index)
    fwd_mask = pd.Series(stamps >= start, index=panel.index)
    last = disp.dropna()
    pct = float((last.rank(pct=True)).iloc[-1]) if len(last) else None
    return {
        "latest": {
            "as_of": str(last.index[-1]) if len(last) else None,
            "dispersion": float(last.iloc[-1]) if len(last) else None,
            "percentile_in_history": pct,
        },
        "history": {"dispersion": _ts_ic(disp, dd), "realised_vol_baseline": _ts_ic(vol, dd)},
        "forward": {"dispersion": _ts_ic(pd.Series(disp[fwd_mask]), pd.Series(dd[fwd_mask])), "realised_vol_baseline": _ts_ic(pd.Series(vol[fwd_mask]), pd.Series(dd[fwd_mask]))},
        "corr_with_vol": _corr(disp, vol),
        "reading": (
            "ic > 0 means a higher score came before a deeper 21-day fall. n_eff counts non-overlapping windows. "
            "Descriptive history, not evidence; the forward row starts at the lab's start date. Shadow only: crash_guard is unchanged."
        ),
    }


def _corr(a: pd.Series, b: pd.Series) -> float | None:
    both = pd.concat([a, b], axis=1).dropna()
    if len(both) < MIN_PAIRS:
        return None
    return _rank_corr(both.iloc[:, 0], both.iloc[:, 1])


def _tones(db: Session, symbols: set[str]) -> dict[date, dict[str, float]]:
    by_day: dict[date, dict[str, float]] = {}
    for row in db.query(NewsToneScore).filter(NewsToneScore.n_headlines > 0).all():
        if row.symbol in symbols:
            by_day.setdefault(row.day, {})[row.symbol] = float(row.tone)
    return by_day


def compute(db: Session, panel: pd.DataFrame, real: pd.DataFrame, bench: pd.Series, start: date) -> dict[str, Any]:
    """Both checks from the panel the nightly run already loaded; the caller stores and commits."""
    from datetime import UTC, datetime

    tones = _tones(db, set(panel.columns))
    return {
        "news_follow": news_follow_check(tones, panel),
        "dispersion": dispersion_check(panel, real, bench.ffill(), start),
        "etf_rules": etf_rules.compute(db, bench.ffill()),
        "regime_rule": regime_rule.compute(db, bench.ffill()),
        "news_reaction": news_reaction.compute(db, panel, bench.ffill()),
        "computed_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }


def store(db: Session, payload: dict[str, Any]) -> None:
    from app.foundation.settings import upsert_public_settings

    upsert_public_settings(db, {KEY: payload})


def stored(db: Session) -> dict[str, Any] | None:
    from app.foundation.settings import get_setting_row

    value = get_setting_row(db, KEY)
    return value if isinstance(value, dict) else None


__all__ = ["KEY", "compute", "dispersion_check", "news_follow_check", "store", "stored"]
