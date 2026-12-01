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
