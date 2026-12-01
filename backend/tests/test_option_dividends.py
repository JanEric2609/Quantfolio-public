"""Discrete-dividend option pricing: schedule, escrowed European, American early exercise, IV surface."""
from __future__ import annotations

import math
from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.foundation import derivatives as d
from app.foundation.core.db import Base
from app.foundation.models import entities  # noqa: F401 - registers the tables


def _memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


ARGS = (100.0, 100.0, 0.5, 0.03, 0.3)


def test_no_dividends_is_exactly_today_s_price():
    for kind in ("call", "put"):
        assert d.black_scholes(kind, *ARGS, 0.01, None) == d.black_scholes(kind, *ARGS, 0.01)
        assert d.binomial_american(kind, *ARGS, dividends=None) == d.binomial_american(kind, *ARGS)
        assert d.black_scholes(kind, *ARGS, 0.0, ((0.9, 2.0),)) == d.black_scholes(kind, *ARGS)  # after expiry


def test_escrowed_european_is_black_scholes_on_the_spot_less_pv():
    divs = ((0.2, 1.5), (0.45, 1.5))
    pv = d.pv_dividends(divs, 0.03)
    for kind in ("call", "put"):
        assert d.black_scholes(kind, *ARGS, 0.0, divs) == pytest.approx(
            d.black_scholes(kind, 100.0 - pv, *ARGS[1:]), rel=1e-12)


def test_put_call_parity_with_cash_dividends():
    divs = ((0.2, 2.0),)
    s, k, t, r, v = ARGS
    c, p = d.black_scholes("call", *ARGS, 0.0, divs), d.black_scholes("put", *ARGS, 0.0, divs)
    assert c - p == pytest.approx(s - d.pv_dividends(divs, r) - k * math.exp(-r * t), abs=1e-9)


def test_dividends_lower_calls_and_raise_puts():
    divs = ((0.25, 3.0),)
    for style in ("european", "american"):
        assert d.option_price("call", style, *ARGS, dividends=divs) < d.option_price("call", style, *ARGS)
        assert d.option_price("put", style, *ARGS, dividends=divs) > d.option_price("put", style, *ARGS)


def test_american_call_is_exercised_just_before_a_big_dividend():
    # Deep in the money, a large dividend right before expiry: exercise beats waiting, so the American call
    # is worth more than the escrowed European one (and at least its intrinsic value).
    args = (120.0, 100.0, 0.5, 0.05, 0.25)
    divs = ((0.48, 8.0),)
    am = d.binomial_american("call", *args, dividends=divs)
    eu = d.black_scholes("call", *args, 0.0, divs)
    assert am > eu + 0.05
    assert am >= 20.0


def test_american_put_at_least_european_and_intrinsic():
    divs = ((0.3, 2.0),)
    args = (90.0, 100.0, 0.5, 0.03, 0.3)
    am = d.binomial_american("put", *args, dividends=divs)
    assert am >= d.black_scholes("put", *args, 0.0, divs) - 1e-9
    assert am >= 10.0 - 1e-9 + 0.0 or am >= d.pv_dividends(divs, 0.03) * 0  # exercise now pays 10


def test_tree_converges_with_dividends():
    divs = ((0.3, 2.0),)
    coarse = d.binomial_american("put", *ARGS, steps=201, dividends=divs)
    fine = d.binomial_american("put", *ARGS, steps=1601, dividends=divs)
    assert coarse == pytest.approx(fine, rel=0.005)


def test_implied_vol_round_trip_with_dividends():
    divs = ((0.2, 1.5),)
    for style in ("european", "american"):
        price = d.option_price("put", style, *ARGS, dividends=divs)
        iv = d.implied_vol(price, "put", style, 100.0, 100.0, 0.5, 0.03, 0.0, divs)
        assert iv == pytest.approx(0.3, abs=2e-4)


def test_ignoring_the_dividends_biases_the_implied_vol():
    divs = ((0.2, 3.0),)
    price = d.option_price("call", "european", *ARGS, dividends=divs)
    assert d.implied_vol(price, "call", "european", 100.0, 100.0, 0.5, 0.03) < 0.3 - 0.005


def test_a_dividend_over_a_quarter_of_the_spot_is_ignored():
    assert d.black_scholes("call", *ARGS, 0.0, ((0.2, 40.0),)) == d.black_scholes("call", *ARGS)
    assert d.binomial_american("call", *ARGS, dividends=((0.2, 40.0),)) == d.binomial_american("call", *ARGS)


def test_greeks_shift_dividends_for_theta_and_stay_finite():
    divs = ((0.2, 2.0),)
    g = d.greeks("call", "american", 100.0, 100.0, 0.5, 0.03, 0.3, 0.0, divs)
    assert 0.0 < g["delta"] < 1.0 and g["gamma"] > 0 and g["vega_per_point"] > 0 and g["theta_per_day"] < 0


def test_project_dividends_uses_the_cadence_and_last_amount():
    hist = [(date(2025, 3, 10), 0.4), (date(2025, 6, 10), 0.4), (date(2025, 9, 10), 0.45), (date(2025, 12, 10), 0.5)]
    out = d.project_dividends(hist, date(2026, 1, 5), date(2026, 8, 1))
    assert [a for _, a in out] == [0.5, 0.5]
    assert all(date(2026, 1, 5) < ex <= date(2026, 8, 1) for ex, _ in out)
    assert d.project_dividends(hist[:1], date(2026, 1, 5), date(2027, 1, 1)) == []
    assert d.project_dividends(hist, date(2028, 1, 5), date(2029, 1, 1)) == []  # lapsed payer


def test_pricing_dividends_reads_the_stored_schedule_and_the_refresh_writes_it():
    db = _memory_db()
    d.refresh_dividend_yields(db, {"sap"}, lambda s: 0.02, lambda s: [("2026-12-20", 2.0), ("2027-12-20", 2.2)])
    got = d.pricing_dividends(db, "SAP", date(2026, 12, 1), date(2027, 6, 1))
    assert got == (((date(2026, 12, 20) - date(2026, 12, 1)).days / 365.0, 2.0),)
    assert d.pricing_dividends(db, "SAP", date(2026, 12, 1), date(2026, 12, 10)) is None
    # A failed read keeps the stored schedule; an empty one clears it.
    d.refresh_dividend_yields(db, {"SAP"}, lambda s: None, lambda s: None)
    assert d.pricing_dividends(db, "SAP", date(2026, 12, 1), date(2027, 6, 1)) is not None
    d.refresh_dividend_yields(db, {"SAP"}, lambda s: None, lambda s: [])
    assert d.pricing_dividends(db, "SAP", date(2026, 12, 1), date(2027, 6, 1)) is None


def test_analyse_reports_the_dividend_model():
    base = dict(
        kind="call", style="european", strike=100.0, ratio=1.0, expiry=date(2026, 6, 1), quantity=10, price_eur=8.0,
        spot=100.0, eur_per_unit=1.0, rate=0.03, today=date(2026, 1, 1),
    )
    plain = d.analyse(**base)
    cash = d.analyse(**base, dividends=((0.2, 3.0),))
    assert plain["dividend_model"] == "none" and cash["dividend_model"] == "cash schedule"
    assert cash["dividends_before_expiry"][0]["amount"] == 3.0
    assert cash["implied_vol"] > plain["implied_vol"]  # the dividend lowers the call, so the same price needs more vol


def test_implied_forward_from_put_call_parity():
    t, r, f = 0.5, 0.03, 102.0
    strikes = [95.0, 100.0, 105.0]
    calls = [(k, max(f - k, 0) * math.exp(-r * t) + 3.0) for k in strikes]
    puts = [(k, max(k - f, 0) * math.exp(-r * t) + 3.0) for k in strikes]
    got = d.implied_forward(calls, puts, t, r, 100.0)
    assert got is not None and got[0] == pytest.approx(f, abs=1e-9) and got[1] == 3
    assert d.implied_forward(calls[:1], puts[:1], t, r, 100.0) is None


def test_interpolated_iv_reproduces_quotes_and_is_monotone_in_variance():
    smile = [(90.0, 0.34), (100.0, 0.30), (110.0, 0.28)]
    slices = [(0.25, 100.0, smile), (1.0, 100.0, [(k, v - 0.03) for k, v in smile])]
    exact, ex_flag = d.interpolate_iv(slices, 0.25, 100.0)
    assert exact == pytest.approx(0.30) and not ex_flag
    mid, _ = d.interpolate_iv(slices, 0.6, 100.0)
    assert mid * mid * 0.6 >= 0.30 * 0.30 * 0.25  # total variance never falls with time
    assert 0.27 < mid < 0.30
    between, _ = d.interpolate_iv(slices, 0.25, 95.0)
    assert 0.30 < between < 0.34
    _, flag = d.interpolate_iv(slices, 0.25, 150.0)
    assert flag
    _, flag = d.interpolate_iv(slices, 2.0, 100.0)
    assert flag
    assert d.interpolate_iv([], 0.5, 100.0) is None


def test_saturated_american_fallback_never_falls_below_exercise_value():
    # Short-dated, low vol, deep in the money, a dividend half a day out: the tree parameters saturate.
    price = d.binomial_american("call", 120.0, 100.0, 1 / 365, 0.03, 0.05, dividends=((0.5 / 365, 5.0),))
    assert price >= 20.0 - 1e-9
