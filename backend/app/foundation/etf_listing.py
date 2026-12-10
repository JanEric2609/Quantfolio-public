"""Find the listing Yahoo actually prices for a UCITS fund (Discover audit, 2026-12-01).

justETF gives a fund's ticker, and ``etf_universe`` appends ``.DE`` to it. Many
share classes (hedged, USD, GBP) do not trade on Xetra under that ticker: on
2026-12-01, 163 Discover funds (X71U.DE, QDVJ.DE, TAGH.DE, ...) had no price
history at all and were rejected unseen. Yahoo's search by ISIN names the real
listings (X71U.L, AGGU.L, TIP1A.SW).

Rule: keep the ``.DE`` guess when Yahoo has bars for it (a German investor's
first venue, and Yahoo's search does not always list Xetra). Otherwise take
the ISIN search's first ETF listing on a European venue, in ``VENUE_ORDER``.
When neither works the guess is kept, and the history stage rejects it as
before. Answers are cached per ISIN on disk for ``TTL_DAYS``.
"""
from __future__ import annotations

import json
import logging
import os
import time
from collections.abc import Callable
from typing import Any

logger = logging.getLogger(__name__)

_BACKEND_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CACHE_PATH = os.path.join(_BACKEND_ROOT, ".cache", "etf_universe", "etf_listings.json")
TTL_DAYS = 30
#: A fund with no listing found is asked again sooner: a new listing or a better filter may find one.
UNRESOLVED_TTL_DAYS = 7
#: Yahoo suffixes in order of preference for a EUR investor.
VENUE_ORDER = (".DE", ".F", ".AS", ".PA", ".MI", ".SW", ".L")

HasBars = Callable[[str], bool]
SearchIsin = Callable[[str], list[str]]


def _yahoo_has_bars(symbol: str) -> bool:
    import yfinance as yf

    try:
        return not yf.Ticker(symbol).history(period="5d").empty
    except Exception:  # noqa: BLE001 - unknown symbols raise KeyError inside yfinance
        return False


def _yahoo_search_isin(isin: str) -> list[str]:
    import yfinance as yf

    try:
        quotes = yf.Search(isin, max_results=10).quotes or []
    except Exception:  # noqa: BLE001 - search is a fallback; the guess stands without it
        return []
    return fund_symbols(quotes)


def fund_symbols(quotes: list[dict[str, Any]]) -> list[str]:
    """The exchange listings among Yahoo's search hits.

    Yahoo files some exchange-traded UCITS ETFs as MUTUALFUND (UIGB.AS on Amsterdam, 2026-12-10), so a fund type
    counts when its symbol carries a real venue suffix; the Luxembourg "<ISIN>-USD.LU" pages are NAV rows, not
    listings, and match no suffix in VENUE_ORDER.
    """
    return [
        str(q["symbol"]) for q in quotes
        if q.get("symbol") and q.get("quoteType") in ("ETF", "MUTUALFUND")
        and str(q["symbol"]).upper().endswith(VENUE_ORDER)
    ]


def pick_listing(guess: str, isin: str, *, has_bars: HasBars, search: SearchIsin) -> tuple[str, str]:
    """``(symbol, how)``: how is ``guess``, ``search`` or ``unresolved``."""
    if has_bars(guess):
        return guess, "guess"
    found = search(isin)
    for suffix in VENUE_ORDER:
        for sym in found:
            if sym.upper().endswith(suffix):
                return sym.upper(), "search"
    return guess, "unresolved"


def _load() -> dict[str, Any]:
    try:
        with open(CACHE_PATH, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(cache: dict[str, Any]) -> None:
    try:
        os.makedirs(os.path.dirname(CACHE_PATH), exist_ok=True)
        tmp = f"{CACHE_PATH}.tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(cache, fh)
        os.replace(tmp, CACHE_PATH)
    except OSError:
        logger.warning("etf_listing: could not write %s", CACHE_PATH)


def resolve_listings(
    funds: list[tuple[str, str]],
    *,
    has_bars: HasBars | None = None,
    search: SearchIsin | None = None,
    now: float | None = None,
    workers: int = 8,
) -> dict[str, str]:
    """``{isin: yahoo symbol}`` for ``(guess, isin)`` pairs, cached per ISIN.

    An entry is reused while younger than ``TTL_DAYS`` and made for the same guess.
    """
    from concurrent.futures import ThreadPoolExecutor

    has_bars = has_bars or _yahoo_has_bars
    search = search or _yahoo_search_isin
    now = time.time() if now is None else now
    cache = _load()
    out: dict[str, str] = {}
    todo: list[tuple[str, str]] = []
    for guess, isin in funds:
        hit = cache.get(isin)
        ttl = UNRESOLVED_TTL_DAYS if isinstance(hit, dict) and hit.get("how") == "unresolved" else TTL_DAYS
        if isinstance(hit, dict) and hit.get("guess") == guess and now - float(hit.get("at", 0)) < ttl * 86400:
            out[isin] = str(hit["symbol"])
        else:
            todo.append((guess, isin))
    if todo:
        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            answers = list(pool.map(lambda gi: pick_listing(gi[0], gi[1], has_bars=has_bars, search=search), todo))
        moved = 0
        for (guess, isin), (symbol, how) in zip(todo, answers, strict=True):
            out[isin] = symbol
            cache[isin] = {"guess": guess, "symbol": symbol, "how": how, "at": now}
            moved += symbol != guess
        _save(cache)
        logger.info("etf_listing: resolved %d fund(s), %d moved off their .DE guess", len(todo), moved)
    return out
