"""The option-smirk signal (ADR 0028, research only; never a desk cell).

Xing, Zhang & Zhao (2010): a steep smirk, where out-of-the-money puts cost much more implied volatility than
at-the-money calls, predicts weak returns over the next weeks. Alpaca's option snapshots carry implied
volatility and Greeks but no open interest, so dealer gamma cannot be computed; the smirk can.

Score = -(IV of the OTM put with |delta| nearest 0.25 minus the IV of the call with delta nearest 0.5), on the
expiry 20-60 days out that is nearest 40 days. Higher = flatter smirk = predicted to do better. A name without
a usable chain is left out. The chain is read once a night just before the lab scores, throttled to 150
requests a minute (Basic allows 200), and kept in one internal ``app_settings`` key.
"""
from __future__ import annotations

import logging
import math
import time
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.foundation.providers.alpaca_provider import AlpacaProvider, DataUnavailable
from app.foundation.settings import get_setting_row, upsert_public_settings

logger = logging.getLogger(__name__)

KEY = "forward_lab_option_smirk_json"
#: Names whose liquid quotes are also kept for the smile fit (S1): ten large, heavily traded US names.
SNAPSHOT_NAMES = ("AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA", "JPM", "XOM", "JNJ")
SNAPSHOT_PER_EXPIRY = 30
SNAPSHOT_DELTA = (0.05, 0.95)
MIN_DAYS, MAX_DAYS, TARGET_DAYS = 20, 60, 40
PUT_DELTA, CALL_DELTA = 0.25, 0.5
REQUESTS_PER_MINUTE = 150
#: Stop after this long: the night has other jobs.
DEADLINE_S = 45 * 60


class TokenBucket:
    """At most *rate* requests a minute; ``wait`` sleeps when the minute's tokens are used."""

    def __init__(self, rate: int = REQUESTS_PER_MINUTE, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self.rate, self.clock, self.sleep = rate, clock, sleep
        self.tokens = float(rate)
        self.at = clock()

    def wait(self) -> None:
        now = self.clock()
        self.tokens = min(float(self.rate), self.tokens + (now - self.at) * self.rate / 60.0)
        self.at = now
        if self.tokens < 1.0:
            pause = (1.0 - self.tokens) * 60.0 / self.rate
            self.sleep(pause)
            self.at = self.clock()
            self.tokens = 1.0
        self.tokens -= 1.0


#: Quote filters in the spirit of Xing, Zhang & Zhao (2010): a two-sided quote, a plausible volatility, and a
#: spread that leaves the implied volatility meaningful (Alpaca's indicative feed is noisy on stale quotes).
IV_MIN, IV_MAX = 0.03, 2.0
MAX_REL_SPREAD = 0.5


def usable(row: dict[str, Any]) -> bool:
    """A row with a plausible IV and, where the quote is known, bid > 0, ask >= bid and a spread of at most half the mid."""
    if not IV_MIN <= row["iv"] <= IV_MAX:
        return False
    bid, ask = row.get("bid"), row.get("ask")
    if bid is None or ask is None:
        return True  # a chain stored before quotes were read
    if bid <= 0 or ask < bid:
        return False
    return (ask - bid) / ((ask + bid) / 2.0) <= MAX_REL_SPREAD


def smirk_score(chain: list[dict[str, Any]], today: date) -> float | None:
    """-(OTM put IV - ATM call IV) on the expiry nearest 40 days (20-60 days out), or ``None``.

    Rows that fail :func:`usable` are ignored, so a name whose only quotes are one-sided or stale is left out."""
    by_expiry: dict[date, list[dict[str, Any]]] = {}
    for row in (r for r in chain if usable(r)):
        days = (row["expiration"] - today).days
        if MIN_DAYS <= days <= MAX_DAYS:
            by_expiry.setdefault(row["expiration"], []).append(row)
    for expiry in sorted(by_expiry, key=lambda e: abs((e - today).days - TARGET_DAYS)):
        rows = by_expiry[expiry]
        puts = [r for r in rows if r["type"] == "put" and r["delta"] < 0]
        calls = [r for r in rows if r["type"] == "call" and r["delta"] > 0]
        if not puts or not calls:
            continue
        put = min(puts, key=lambda r: abs(abs(r["delta"]) - PUT_DELTA))
        call = min(calls, key=lambda r: abs(r["delta"] - CALL_DELTA))
        if abs(abs(put["delta"]) - PUT_DELTA) > 0.15 or abs(call["delta"] - CALL_DELTA) > 0.2:
            continue
        return -(put["iv"] - call["iv"])
    return None


def liquid_rows(chain: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Quotes with a two-sided market and a delta that is neither deep in nor far out of the money, as plain JSON
    (dates as text). A smile fit needs the wings, so a long expiry is thinned evenly across its strikes
    (``SNAPSHOT_PER_EXPIRY`` per type) instead of being cut at the money."""
    lo, hi = SNAPSHOT_DELTA
    keep = [r for r in chain if "bid" in r and "ask" in r and r["ask"] >= r["bid"] > 0
            and lo <= abs(float(r["delta"])) <= hi and _finite(r.get("iv")) and _finite(r["bid"]) and _finite(r["ask"])]
    groups: dict[tuple[Any, str], list[dict[str, Any]]] = {}
    for r in keep:
        groups.setdefault((r["expiration"], r["type"]), []).append(r)
    out: list[dict[str, Any]] = []
    for (_exp, _kind), rows in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1])):
        rows.sort(key=lambda r: r["strike"])
        if len(rows) > SNAPSHOT_PER_EXPIRY:
            step = (len(rows) - 1) / (SNAPSHOT_PER_EXPIRY - 1)
            rows = [rows[round(k * step)] for k in range(SNAPSHOT_PER_EXPIRY)]
        out.extend({"expiration": r["expiration"].isoformat(), "type": r["type"], "strike": r["strike"],
                    "iv": r["iv"], "delta": r["delta"], "bid": r["bid"], "ask": r["ask"]} for r in rows)
    return out


def _finite(value: Any) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def save_snapshot(db: Session, symbol: str, today: date, chain: list[dict[str, Any]]) -> bool:
    """Keep tonight's liquid quotes of *symbol* with its last cached close (once per name and day)."""
    from app.foundation import market
    from app.foundation.models.entities import OptionChainSnapshot

    rows = liquid_rows(chain)
    if not rows:
        return False
    if db.query(OptionChainSnapshot).filter_by(as_of=today, symbol=symbol).first() is not None:
        return False
    try:
        with db.begin_nested():
            db.add(OptionChainSnapshot(as_of=today, symbol=symbol, spot=market.latest_cached_close(db, symbol), rows_json=rows))
    except IntegrityError:
        return False  # a second run of the same night got there first
    return True


def collect(db: Session, provider: AlpacaProvider, symbols: list[str], now: datetime,
            bucket: TokenBucket | None = None, deadline_s: float = DEADLINE_S,
            clock: Callable[[], float] = time.monotonic) -> dict[str, Any]:
    """Read one chain per symbol (each page counts against the bucket) and store the scores.

    A 429 (rate limited despite the bucket) stops the night's scan like the deadline does: the names read so far
    are kept, and ``stopped`` says why, in the result and in the stored value."""
    bucket = bucket or TokenBucket()
    started = clock()
    today = now.astimezone(UTC).date()
    scores: dict[str, float] = {}
    stopped = None
    for sym in symbols:
        if clock() - started > deadline_s:
            stopped = "deadline"
            break
        try:
            chain = provider.option_chain(sym, today + timedelta(days=MIN_DAYS), today + timedelta(days=MAX_DAYS),
                                          before_request=bucket.wait)
        except DataUnavailable:
            stopped = "options_not_entitled"
            break
        except (ValueError, OSError, httpx.HTTPError) as exc:
            # httpx's timeouts are not OSErrors: one slow chain failed the whole nightly job on 2026-12-15.
            if "HTTP 429" in str(exc):
                stopped = "rate_limited"
                logger.info("option smirk: rate limited after %d name(s); stopping tonight's scan", len(scores))
                break
            logger.debug("option chain failed for a symbol: %s", type(exc).__name__)
            continue
        if sym in SNAPSHOT_NAMES:
            save_snapshot(db, sym, today, chain)
        value = smirk_score(chain, today)
        if value is not None:
            scores[sym] = round(value, 6)
    upsert_public_settings(db, {KEY: {"collected_on": today.isoformat(), "scores": scores, "stopped": stopped}})
    db.commit()
    return {"names": len(scores), "asked": len(symbols), "stopped": stopped}


def stored_scores(db: Session, as_of: str) -> dict[str, float]:
    """The scores collected the night after *as_of* (never earlier: no look-ahead), else empty."""
    value = get_setting_row(db, KEY)
    if not isinstance(value, dict):
        return {}
    try:
        collected = date.fromisoformat(str(value.get("collected_on")))
        day = date.fromisoformat(as_of)
    except ValueError:
        return {}
    if not (day < collected <= day + timedelta(days=4)):
        return {}
    return {k: float(v) for k, v in (value.get("scores") or {}).items()}
