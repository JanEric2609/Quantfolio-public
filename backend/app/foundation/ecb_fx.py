"""ECB euro foreign exchange reference rates, by date, for tax conversions.

§ 20 Abs. 4 S. 1 Hs. 2 EStG: a gain on a position bought or sold in a foreign
currency is computed with each leg converted at the rate of its own day. The
ECB reference rate (published about 16:00 CET on TARGET days) is the rate
German banks and the BMF use for this; Yahoo's ``EUR<ccy>=X`` bars are market
quotes at an arbitrary time of day, so they are only the fallback.

Rates come from the ECB Data Portal (``EXR.D.<CCY>.EUR.SP00.A``, units of the
currency per euro), one request per currency and calendar year, memoised; a year
is fetched again (at most every :data:`REFRESH_SECONDS`) when a day after its
last fixing is asked for. A day without a fixing (weekend, TARGET holiday) uses
the last fixing at most :data:`MAX_CARRY_DAYS` before it.
"""
from __future__ import annotations

import csv
import io
import logging
from datetime import date, timedelta
import time
from threading import Lock

import httpx
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

ECB_URL = "https://data-api.ecb.europa.eu/service/data/EXR/D.{ccy}.EUR.SP00.A"
MAX_CARRY_DAYS = 5
_TIMEOUT = 15.0

_cache: dict[tuple[str, int], tuple[dict[date, float], float, date]] = {}
# A year that may still gain fixings is re-fetched at most this often, and only
# when a later day than its last fixing is asked for (audit 2026-11-15, 2.12:
# the year was cached for the life of the process, so trades after the first
# fetch fell back to market rates until the worker restarted).
REFRESH_SECONDS = 6 * 3600
_lock = Lock()


def _fetch_year(ccy: str, year: int) -> dict[date, float]:
    """``{day: units of ccy per EUR}`` for one calendar year; empty on any failure."""
    params = {"startPeriod": f"{year}-01-01", "endPeriod": f"{year}-12-31", "format": "csvdata"}
    try:
        with httpx.Client(timeout=_TIMEOUT) as client:
            resp = client.get(ECB_URL.format(ccy=ccy), params=params)
            resp.raise_for_status()
    except Exception as exc:  # noqa: BLE001 - an outage means "no ECB rate", never a crash
        logger.warning("ECB reference rates for %s %s unavailable: %s", ccy, year, exc)
        return {}
    out: dict[date, float] = {}
    for row in csv.DictReader(io.StringIO(resp.text)):
        try:
            value = float(row["OBS_VALUE"])
            day = date.fromisoformat(row["TIME_PERIOD"][:10])
        except (KeyError, TypeError, ValueError):
            continue
        if value > 0:
            out[day] = value
    return out


ECB_DAILY_URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist-90d.xml"


def fetch_recent_table() -> dict[date, dict[str, float]]:
    """``{day: {ccy: units per EUR}}`` for the ECB's last 90 days, every currency in ONE request.

    The per-currency data-API (``_fetch_year``) timed out or answered 503 for most of 13 currencies at 16:30
    on 2026-12-02 and 2026-12-03, and the refresh asked again for each of the 7 days. This file is one small
    request for all of them. Empty on any failure.
    """
    import re

    try:
        with httpx.Client(timeout=_TIMEOUT) as client:
            resp = client.get(ECB_DAILY_URL)
            resp.raise_for_status()
    except Exception as exc:  # noqa: BLE001 - an outage means "no table", never a crash
        logger.warning("ECB daily file unavailable: %s", exc)
        return {}
    out: dict[date, dict[str, float]] = {}
    for day_s, body in re.findall(r"<Cube time=.(\d{4}-\d{2}-\d{2}).>(.*?)</Cube>", resp.text, re.S):
        rates = {c: float(r) for c, r in re.findall(r"currency=.([A-Z]{3}). rate=.([\d.]+)", body) if float(r) > 0}
        if rates:
            out[date.fromisoformat(day_s)] = rates
    return out


def _year(ccy: str, year: int, *, needed: date | None = None) -> dict[date, float]:
    key = (ccy, year)
    with _lock:
        cached = _cache.get(key)
    if cached is not None:
        rates, fetched_at, fetched_on = cached
        last = max(rates) if rates else None
        # Fetched after the year ended: it has every fixing it will ever have.
        complete = fetched_on.year > year or (last is not None and needed is not None and needed <= last)
        if complete or time.monotonic() - fetched_at < REFRESH_SECONDS:
            return rates
    fresh = _fetch_year(ccy, year)
    # A failed fetch is not cached, so the next sync tries again; the stale year stays usable.
    if fresh:
        with _lock:
            _cache[key] = (fresh, time.monotonic(), date.today())
        return fresh
    return cached[0] if cached is not None else {}


def ecb_eur_per_unit_exact(currency: str, on: date) -> float | None:
    """EUR per unit at the fixing published for exactly *on*; ``None`` when there is none (no carry from earlier days)."""
    ccy = currency.upper()
    if ccy == "EUR":
        return 1.0
    rate = _year(ccy, on.year, needed=on).get(on)
    return 1.0 / rate if rate else None


def ecb_eur_per_unit(currency: str, on: date) -> float | None:
    """EUR per one unit of *currency* at the ECB reference rate of *on* (or the last fixing before it)."""
    ccy = currency.upper()
    if ccy == "EUR":
        return 1.0
    for back in range(MAX_CARRY_DAYS + 1):
        day = on - timedelta(days=back)
        rate = _year(ccy, day.year, needed=on).get(day)
        if rate:
            return 1.0 / rate
    return None


def market_eur_per_unit(db: Session, currency: str, on: date) -> tuple[float | None, int | None]:
    """``(EUR per unit, age in days)`` from stored FX bars, carried at most ``MAX_FX_CARRY_DAYS``; ``(None, None)`` if none."""
    from app.foundation.eur_prices import MAX_FX_CARRY_DAYS, eur_per_unit_by_date

    days = max(40, (date.today() - on).days + 40)
    rates = eur_per_unit_by_date(db, currency.upper(), days=days) or {}
    for back in range(MAX_FX_CARRY_DAYS + 1):
        value = rates.get((on - timedelta(days=back)).isoformat())
        if value:
            return value, back
    return None, None


def eur_per_unit(db: Session, currency: str, on: date) -> tuple[float | None, str]:
    """``(EUR per unit, source)``: the ECB reference rate, else the market rate from stored FX bars.

    Kept for existing callers; ``app.foundation.fx.rate`` also says how old the rate is and refuses the market
    fallback for tax reads.
    """
    ccy = currency.upper()
    if ccy == "EUR":
        return 1.0, "identity"
    rate = ecb_eur_per_unit(ccy, on)
    if rate is not None:
        return rate, "ecb"
    value, _age = market_eur_per_unit(db, ccy, on)
    return (value, "market") if value is not None else (None, "none")


def clear_cache() -> None:
    with _lock:
        _cache.clear()
