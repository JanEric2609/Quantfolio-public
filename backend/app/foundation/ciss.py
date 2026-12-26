"""ECB Composite Indicator of Systemic Stress (CISS), read-only and descriptive.

The CISS is a daily 0-1 index of financial stress in the euro area, published by
the ECB Data Portal (series ``CISS.D.U2.Z0Z.4F.EC.SS_CIN.IDX``). Nothing in the
app trades on it: it is a monitor shown beside the regime state, so the owner can
see whether the jump model and an independent stress gauge agree. The level is
the reading's rank inside the window fetched (a percentile), not a cutoff taken
from a paper, so there is no number to tune.

An outage means "no reading", never an error: the endpoint answers
``available: false`` with a reason.
"""
from __future__ import annotations

import csv
import io
import logging
import time
from datetime import date
from threading import Lock
from typing import Any

import httpx

from app.foundation.lang import tr

logger = logging.getLogger(__name__)

CISS_URL = "https://data-api.ecb.europa.eu/service/data/CISS/D.U2.Z0Z.4F.EC.SS_CIN.IDX"
WINDOW_OBSERVATIONS = 1300  # about five trading years
MIN_OBSERVATIONS = 250  # a percentile of fewer than a year of days says little
REFRESH_SECONDS = 6 * 3600
_TIMEOUT = 15.0

_cache: tuple[float, list[tuple[date, float]]] | None = None
_lock = Lock()


def parse_csv(text: str) -> list[tuple[date, float]]:
    """``[(day, value)]`` in date order from the Data Portal's ``csvdata`` answer; bad rows are skipped."""
    out: dict[date, float] = {}
    for row in csv.DictReader(io.StringIO(text)):
        try:
            value = float(row["OBS_VALUE"])
            day = date.fromisoformat(row["TIME_PERIOD"][:10])
        except (KeyError, TypeError, ValueError):
            continue
        if 0.0 <= value <= 1.0:
            out[day] = value
    return sorted(out.items())


def fetch_series() -> list[tuple[date, float]]:
    """The last :data:`WINDOW_OBSERVATIONS` readings, memoised for :data:`REFRESH_SECONDS`; empty on any failure."""
    global _cache
    with _lock:
        if _cache is not None and time.monotonic() - _cache[0] < REFRESH_SECONDS:
            return _cache[1]
    params = {"format": "csvdata", "lastNObservations": str(WINDOW_OBSERVATIONS)}
    try:
        with httpx.Client(timeout=_TIMEOUT) as client:
            resp = client.get(CISS_URL, params=params)
            resp.raise_for_status()
    except Exception as exc:  # noqa: BLE001 - an outage means "no reading", never a crash
        logger.warning("ECB CISS unavailable: %s", exc)
        return []
    series = parse_csv(resp.text)
    if len(series) >= MIN_OBSERVATIONS:  # a truncated answer is not cached, so the next request retries
        with _lock:
            _cache = (time.monotonic(), series)
    return series


def reset_cache() -> None:
    global _cache
    with _lock:
        _cache = None


def _level(percentile: float) -> str:
    if percentile >= 0.90:
        return "high"
    if percentile >= 0.60:
        return "raised"
    return "calm"


def reading(series: list[tuple[date, float]]) -> dict[str, Any]:
    """Latest value, its rank in the window, its 20-day change, and a word for it."""
    if len(series) < MIN_OBSERVATIONS:
        return {"available": False, "reason": tr("The ECB stress series could not be read right now.", "Die Stressdaten der EZB konnten gerade nicht geladen werden.")}
    day, value = series[-1]
    values = [v for _, v in series]
    percentile = sum(1 for v in values if v <= value) / len(values)
    change_20d = round(value - series[-21][1], 4) if len(series) > 20 else None
    return {
        "available": True,
        "as_of": day.isoformat(),
        "value": round(value, 4),
        "percentile": round(percentile, 3),
        "level": _level(percentile),
        "change_20d": change_20d,
        "window_days": len(series),
        "source": "ECB Data Portal, CISS",
    }


def current_reading() -> dict[str, Any]:
    return reading(fetch_series())
