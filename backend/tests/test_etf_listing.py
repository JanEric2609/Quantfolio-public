"""A fund's .DE guess moves to a listing Yahoo prices (Discover audit, 2026-12-01)."""
from __future__ import annotations

from app.foundation import etf_listing


def test_a_guess_with_bars_is_kept_without_searching():
    asked: list[str] = []
    out = etf_listing.pick_listing(
        "EUNL.DE", "IE00B4L5Y983", has_bars=lambda s: True, search=lambda i: asked.append(i) or ["IWDA.L"],
    )
    assert out == ("EUNL.DE", "guess") and asked == []


def test_a_dead_guess_takes_the_first_european_venue_in_order():
    out = etf_listing.pick_listing(
        "TIP1A.DE", "LU1459801517", has_bars=lambda s: False,
        search=lambda i: ["TIP1A.L", "LU1459801517-USD.LU", "TIP1A.SW"],
    )
    assert out == ("TIP1A.SW", "search")  # SIX ranks before London


def test_nothing_found_keeps_the_guess():
    out = etf_listing.pick_listing("X.DE", "LU0", has_bars=lambda s: False, search=lambda i: [])
    assert out == ("X.DE", "unresolved")


def test_answers_are_cached_per_isin_and_guess():
    calls: list[str] = []

    def has_bars(sym):
        calls.append(sym)
        return False

    funds = [("X71U.DE", "LU2523865991")]
    first = etf_listing.resolve_listings(funds, has_bars=has_bars, search=lambda i: ["X71U.L"], now=1000.0)
    again = etf_listing.resolve_listings(funds, has_bars=has_bars, search=lambda i: [], now=2000.0)
    assert first == again == {"LU2523865991": "X71U.L"} and calls == ["X71U.DE"]
    stale = etf_listing.resolve_listings(
        funds, has_bars=has_bars, search=lambda i: [], now=1000.0 + etf_listing.TTL_DAYS * 86400 + 1,
    )
    assert stale == {"LU2523865991": "X71U.DE"} and len(calls) == 2


def test_a_fund_typed_listing_on_a_real_venue_counts_but_a_luxembourg_nav_page_does_not():
    quotes = [
        {"symbol": "UIGB.AS", "quoteType": "MUTUALFUND"},      # an exchange-traded UCITS ETF Yahoo files as a fund
        {"symbol": "LU1459801780-GBP.LU", "quoteType": "ETF"},  # a NAV page, no exchange price series
        {"symbol": "ISVQF", "quoteType": "MUTUALFUND"},         # an OTC line without a venue suffix
        {"symbol": "TIGBL.XC", "quoteType": "ETF"},             # Cboe Europe: not a venue we use
    ]
    assert etf_listing.fund_symbols(quotes) == ["UIGB.AS"]


def test_an_old_cached_miss_reads_as_no_listing_not_a_bare_key_error():
    from datetime import UTC, datetime

    from conftest import _memory_db

    from app.foundation.data_backbone import fetch_misses as fm
    from app.foundation.models.entities import FetchMiss

    db = _memory_db()
    db.add(FetchMiss(symbol="X71U.DE", misses=4, last_miss=datetime.now(UTC),
                     message="'exchangeTimezoneName'; yfinance: 'exchangeTimezoneName'"))
    db.commit()
    waiting, message = fm.recently_missed(db, "x71u.de")
    assert waiting and message == "Yahoo has no listing for X71U.DE (unknown or delisted ticker)."



def test_an_unresolved_fund_is_asked_again_after_a_week_not_a_month():
    funds = [("ID37.DE", "IE00004OA765")]
    calls: list[str] = []

    def search(isin):
        calls.append(isin)
        return []

    etf_listing.resolve_listings(funds, has_bars=lambda s: False, search=search, now=1000.0)
    etf_listing.resolve_listings(funds, has_bars=lambda s: False, search=search, now=1000.0 + 6 * 86400)
    assert len(calls) == 1
    etf_listing.resolve_listings(funds, has_bars=lambda s: False, search=search, now=1000.0 + 8 * 86400)
    assert len(calls) == 2
