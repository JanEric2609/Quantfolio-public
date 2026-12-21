"""Named market episodes measured from price history (roadmap R1, 21 Dec 2026).

The Risk tab's stress card used hand-set, rounded shocks (2022 at -25 %). This module measures each episode's
peak-to-trough fall in euros from the stored price series instead, and keeps the rounded figure only as a labelled
fallback when the history does not reach back far enough. Nothing here forecasts and nothing is a probability.

Pure maths (:func:`peak_to_trough`) and one gatherer (:func:`measured_episodes`) with a 12-hour memo, because reading
a long history is slow and the numbers change at most once a day.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy.orm import Session

#: Largest gap between a window edge and the first/last bar we accept, in calendar days.
EDGE_TOLERANCE_DAYS = 10
#: Proxies tried after the configured benchmark, in order. Each is restated in euros by ``eur_prices``.
PROXY_SYMBOLS: tuple[tuple[str, str], ...] = (("^GSPC", "S&P 500 in euros"),)
_TTL_SECONDS = 12 * 3600
_RETRY_SECONDS = 600


@dataclass(frozen=True)
class Episode:
    id: str
    label: str
    start: str  # window start (day before the peak is fine), ISO date
    end: str  # window end, ISO date
    rounded: float | None  # the old hand-set figure; None where there never was one


#: Windows are wide enough to hold the peak and the trough; the measured number is the worst fall inside them.
EPISODES: tuple[Episode, ...] = (
    Episode("gfc_2008", "2008 financial crisis", "2007-10-01", "2009-03-31", -0.50),
    Episode("covid_2020", "Covid crash, Feb to Mar 2020", "2020-02-01", "2020-03-31", -0.34),
    Episode("rates_2022", "2022 rate shock", "2021-12-01", "2022-10-31", -0.25),
    Episode("tariffs_2025", "Tariff sell-off, Feb to Apr 2025", "2025-02-01", "2025-04-30", None),
)

_memo: dict[str, tuple[float, list[dict[str, Any]]]] = {}


def peak_to_trough(closes: dict[str, float], start: str, end: str) -> dict[str, Any] | None:
    """Worst fall from a running peak inside ``[start, end]`` (a negative fraction), or None if the series misses an edge.

    ``closes`` is ``{ISO date: close}``. The series must have a bar within ``EDGE_TOLERANCE_DAYS`` of both edges,
    so a series that starts in 2009 is never read as covering 2008.
    """
    days = sorted(d for d in closes if start <= d <= end and closes[d] > 0)
    if len(days) < 5:
        return None
    if (date.fromisoformat(days[0]) - date.fromisoformat(start)).days > EDGE_TOLERANCE_DAYS:
        return None
    if (date.fromisoformat(end) - date.fromisoformat(days[-1])).days > EDGE_TOLERANCE_DAYS:
        return None
    peak_day, peak = days[0], closes[days[0]]
    worst, worst_peak_day, worst_trough_day = 0.0, days[0], days[0]
    for d in days:
        c = closes[d]
        if c > peak:
            peak, peak_day = c, d
        fall = c / peak - 1.0
        if fall < worst:
            worst, worst_peak_day, worst_trough_day = fall, peak_day, d
    return {"shock": round(worst, 4), "peak": worst_peak_day, "trough": worst_trough_day}


def _measure(db: Session, episode: Episode, symbols: list[tuple[str, str]]) -> dict[str, Any] | None:
    from app.foundation.eur_prices import eur_closes

    days = (date.today() - date.fromisoformat(episode.start)).days + 30
    for symbol, label in symbols:
        closes = eur_closes(db, symbol, days=days)
        hit = peak_to_trough(closes, episode.start, episode.end)
        if hit is not None and hit["shock"] < 0:
            return {**hit, "series": label}
    return None


def measured_episodes(db: Session) -> list[dict[str, Any]]:
    """One row per episode: the measured fall if any series covers it, else the rounded figure, else nothing.

    Row keys: ``id, label, shock, rounded_shock, source ("measured" | "rounded"), series, peak, trough``.
    An episode with neither a measurement nor a rounded figure is left out.
    """
    from app.foundation.eur_prices import benchmark_ticker

    bench = benchmark_ticker(db)
    memo_key = bench
    hit = _memo.get(memo_key)
    if hit and time.monotonic() - hit[0] < _TTL_SECONDS:
        return [dict(r) for r in hit[1]]
    symbols = [(bench, f"{bench} (benchmark)"), *PROXY_SYMBOLS]
    rows: list[dict[str, Any]] = []
    for ep in EPISODES:
        m = _measure(db, ep, symbols)
        if m is not None:
            rows.append({"id": ep.id, "label": ep.label, "shock": m["shock"], "rounded_shock": ep.rounded,
                         "source": "measured", "series": m["series"], "peak": m["peak"], "trough": m["trough"]})
        elif ep.rounded is not None:
            rows.append({"id": ep.id, "label": ep.label, "shock": ep.rounded, "rounded_shock": ep.rounded,
                         "source": "rounded", "series": None, "peak": None, "trough": None})
    stamp = time.monotonic()
    if any(r["source"] == "rounded" for r in rows):
        # A cold or failed price load falls back to rounded figures: look again in ten minutes, not twelve hours.
        stamp -= _TTL_SECONDS - _RETRY_SECONDS
    _memo[memo_key] = (stamp, rows)
    return [dict(r) for r in rows]


def reset_memo() -> None:
    _memo.clear()
