from datetime import date

import pytest

from app.foundation import market, seasonality


def _series(first_year, last_year, *, dec_up=True, jan_always_up=False):
    """Month-end closes: one point per month, December up each year (or down), January optionally always up."""
    pts, price = [], 100.0
    for y in range(first_year, last_year + 1):
        for m in range(1, 13):
            step = 0.02 if (m == 12 and dec_up) or (m == 1 and jan_always_up) else (-0.02 if m == 12 else 0.001)
            price *= 1 + step
            pts.append((date(y, m, 28), price))
    return pts


def test_a_month_that_is_always_up_has_a_full_share_and_the_years_counted():
    s = seasonality.month_stats(_series(2000, 2020), 12, date(2026, 12, 18))
    assert (s["years"], s["up_years"], s["up_share"]) == (21, 21, 1.0)
    assert s["median"] == pytest.approx(0.02, abs=1e-9)


def test_a_month_that_is_always_down_has_a_zero_share():
    s = seasonality.month_stats(_series(2000, 2020, dec_up=False), 12, date(2026, 12, 18))
    assert s["up_share"] == 0.0 and s["median"] < 0


def test_the_running_month_is_left_out():
    pts = _series(2000, 2026)  # 2026 December is in the series but not finished on the 18th
    s = seasonality.month_stats(pts, 12, date(2026, 12, 18))
    assert s["years"] == 26  # 2000..2025, not 2026


def test_january_uses_the_december_before():
    s = seasonality.month_stats(_series(2000, 2020, jan_always_up=True), 1, date(2026, 12, 18))
    assert s["years"] == 20  # 2000 has no December 1999 to start from
    assert s["up_share"] == 1.0


def test_fewer_than_ten_years_gives_nothing():
    assert seasonality.month_stats(_series(2015, 2020), 12, date(2026, 12, 18)) is None


def test_bad_points_are_ignored():
    pts = _series(2000, 2020) + [(date(2021, 3, 1), 0.0), (date(2021, 3, 2), None)]
    assert seasonality.month_stats(pts, 12, date(2026, 12, 18))["years"] == 21


def test_current_month_lines_fall_back_to_the_next_ticker_and_skip_short_history(monkeypatch):
    def fake_history(db, ticker, days=365, allow_live=True):
        pts = {"^990100-USD-STRD": [], "EUNL.DE": _series(2005, 2025), "^GSPC": _series(1990, 2025), "SPY": []}[ticker]
        return [{"date": d, "close": c} for d, c in pts]

    monkeypatch.setattr(market, "history", fake_history)
    lines = seasonality.current_month_lines(None, date(2026, 12, 18))
    assert [(x["index"], x["ticker"]) for x in lines] == [("MSCI World", "EUNL.DE"), ("S&P 500", "^GSPC")]
    assert lines[1]["years"] == 36

    monkeypatch.setattr(market, "history", lambda *a, **k: [])
    assert seasonality.current_month_lines(None, date(2026, 12, 18)) == []


def test_a_failing_provider_is_skipped(monkeypatch):
    def boom(*_a, **_k):
        raise OSError("down")

    monkeypatch.setattr(market, "history", boom)
    assert seasonality.current_month_lines(None, date(2026, 12, 18)) == []
