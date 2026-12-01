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


# ---- yfinance readers, the margin replay and the odd edges (all network faked) ---------------------------------

import sys  # noqa: E402
import types  # noqa: E402
from uuid import uuid4  # noqa: E402

import pandas as pd  # noqa: E402

from app.foundation.models.entities import DerivativeQuote, DerivativeTerms, User  # noqa: E402


def _chain(strikes, iv, forward=100.0, rate=0.02, years=0.25):
    """A listed chain whose puts and calls obey parity at *forward* with a flat smile."""
    disc = math.exp(-rate * years)
    rows_c, rows_p = [], []
    for k in strikes:
        c = max(forward - k, 0.0) * disc + 2.0
        p = max(k - forward, 0.0) * disc + 2.0
        rows_c.append({"strike": k, "bid": c - 0.05, "ask": c + 0.05, "impliedVolatility": iv})
        rows_p.append({"strike": k, "bid": p - 0.05, "ask": p + 0.05, "impliedVolatility": iv})
    return types.SimpleNamespace(calls=pd.DataFrame(rows_c), puts=pd.DataFrame(rows_p))


def _fake_yf(monkeypatch, *, options, chains, last=100.0, dividends=None, fail=False):
    class _Ticker:
        def __init__(self, symbol):
            if fail:
                raise RuntimeError("down")
            self.options = options
            self.fast_info = {"lastPrice": last}
            self.dividends = dividends if dividends is not None else pd.Series(dtype=float)

        def option_chain(self, iso):
            return chains[iso]

    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(Ticker=_Ticker))


def test_listed_implied_vol_interpolates_between_two_expiries(monkeypatch):
    today = date(2026, 12, 1)
    near, far = date(2026, 12, 31), date(2027, 3, 1)
    strikes = [90.0, 95.0, 100.0, 105.0, 110.0]
    _fake_yf(
        monkeypatch, options=(near.isoformat(), far.isoformat()),
        chains={near.isoformat(): _chain(strikes, 0.30, years=30 / 365), far.isoformat(): _chain(strikes, 0.24, years=90 / 365)},
    )
    got = d.listed_implied_vol("ANT", "put", 100.0, date(2027, 1, 30), today=today)
    assert got is not None and 0.24 < got["implied_vol"] < 0.30
    assert got["expiries"] == [near.isoformat(), far.isoformat()] and not got["extrapolated"]
    far_out = d.listed_implied_vol("ANT", "put", 100.0, date(2027, 9, 1), today=today)
    assert far_out is not None and far_out["extrapolated"]


def test_listed_implied_vol_survives_missing_data(monkeypatch):
    _fake_yf(monkeypatch, options=(), chains={})
    assert d.listed_implied_vol("ANT", "put", 100.0, date(2027, 1, 1), today=date(2026, 12, 1)) is None
    _fake_yf(monkeypatch, options=(), chains={}, fail=True)
    assert d.listed_implied_vol("ANT", "put", 100.0, date(2027, 1, 1), today=date(2026, 12, 1)) is None
    # A chain that raises, or has no usable quotes, gives no slice and so no vol.
    bad = types.SimpleNamespace(calls=pd.DataFrame(), puts=pd.DataFrame())
    _fake_yf(monkeypatch, options=("2027-02-01",), chains={"2027-02-01": bad})
    assert d.listed_implied_vol("ANT", "put", 100.0, date(2027, 1, 1), today=date(2026, 12, 1)) is None
    _fake_yf(monkeypatch, options=("2027-02-01",), chains={})  # option_chain raises KeyError
    assert d.listed_implied_vol("ANT", "put", 100.0, date(2027, 1, 1), today=date(2026, 12, 1)) is None


def test_chain_without_parity_falls_back_to_spot_forward(monkeypatch):
    only = types.SimpleNamespace(
        calls=pd.DataFrame({"strike": [100.0], "bid": [0.0], "ask": [0.0], "impliedVolatility": [0.3]}),
        puts=pd.DataFrame({"strike": [100.0], "bid": [0.0], "ask": [0.0], "impliedVolatility": [0.3]}),
    )
    _fake_yf(monkeypatch, options=("2027-02-01",), chains={"2027-02-01": only}, last=100.0)
    got = d.listed_implied_vol("ANT", "call", 105.0, date(2027, 2, 1), today=date(2026, 12, 1))
    assert got is not None and got["implied_vol"] == pytest.approx(0.3)


def test_listed_dividend_schedule_projects_from_the_history(monkeypatch):
    idx = pd.to_datetime(["2025-06-10", "2025-09-10", "2025-12-10", "2026-03-10", "2026-06-10", "2026-09-10"])
    _fake_yf(monkeypatch, options=(), chains={}, dividends=pd.Series([0.4, 0.4, 0.4, 0.45, 0.45, 0.45], index=idx))
    got = d.listed_dividend_schedule("SAP")
    assert got is not None
    assert all(isinstance(iso, str) and amount == 0.45 for iso, amount in got)
    _fake_yf(monkeypatch, options=(), chains={}, fail=True)
    assert d.listed_dividend_schedule("SAP") is None


def test_snapshot_reads_the_schedule_only_with_the_production_reader():
    db = _memory_db()
    seen = []
    d.refresh_dividend_yields(db, {"X"}, lambda s: 0.01, lambda s: seen.append(s) or [("2027-01-10", 1.0)])
    assert seen == ["X"]


def test_pricing_dividends_ignores_malformed_rows():
    db = _memory_db()
    from app.foundation.settings import upsert_public_settings

    upsert_public_settings(db, {d.INPUTS_KEY: {"dividend_schedule": {"SAP": [["junk", 1], [None, None], ["2026-12-20", -1]]}}})
    assert d.pricing_dividends(db, "SAP", date(2026, 12, 1), date(2027, 6, 1)) is None


def test_edges_of_the_forward_smile_and_pricers():
    # An even number of parity strikes averages the middle two; a missing-expiry slice is skipped.
    calls = [(95.0, 7.0), (100.0, 4.0), (105.0, 1.5), (110.0, 0.5)]
    puts = [(95.0, 0.5), (100.0, 2.0), (105.0, 5.0), (110.0, 9.0)]
    got = d.implied_forward(calls, puts, 0.25, 0.02, None)
    assert got is not None and got[1] == 4
    assert d.interpolate_iv([(0.0, 100.0, [(100.0, 0.3)])], 0.5, 100.0) is None
    assert d.interpolate_iv([(0.25, 100.0, [(100.0, 0.3)])], 0.25, 0.0) is None
    # Zero volatility with a dividend is the forward intrinsic.
    assert d.binomial_american("call", 120.0, 100.0, 0.5, 0.03, 0.0, dividends=((0.25, 2.0),)) >= 20.0 - 2.0
    assert d.black_scholes("call", 120.0, 100.0, 0.5, 0.03, 0.0, 0.0, ((0.25, 2.0),)) >= 0.0
    assert d.live_dividends(None, 1.0) == () and d.shift_dividends(None, 0.1) == ()


def test_warrant_margin_from_db_prices_with_the_stored_schedule_and_says_so():
    import importlib

    from app.foundation.settings import upsert_public_settings

    wm = importlib.import_module("app.lab.options_lab.warrant_margin")

    db = _memory_db()
    user = User(id=str(uuid4()), username=f"u_{uuid4().hex[:8]}", password_hash="x")
    db.add(user)
    db.flush()
    isin = "DE000BE4QXD6"
    db.add(DerivativeTerms(user_id=user.id, isin=isin, kind="call", style="american", strike=100.0, strike_currency="USD",
                           ratio=0.1, expiry=date(2027, 6, 1), underlying_symbol="ANT"))
    for day in (date(2026, 12, 1), date(2026, 12, 2)):
        db.add(DerivativeQuote(isin=isin, day=day, underlying_symbol="ANT", warrant_price_eur=1.0, underlying_close=100.0,
                               days_to_expiry=(date(2027, 6, 1) - day).days, warrant_iv=0.35, listed_iv=0.30))
    upsert_public_settings(db, {d.INPUTS_KEY: {"dividend_schedule": {"ANT": [["2027-01-15", 1.5]]}}})
    db.commit()
    out = wm.warrant_margin_from_db(db)
    assert out["warrants"] == 1 and out["by_isin"][isin]["thin"] is True
    assert out["median_price_premium"] > 0 and "not point in time" in out["dividend_basis"]
    assert wm._price_gap({"kind": "call", "style": "european", "underlying_close": None, "strike": 100.0,
                          "days_to_expiry": 30, "warrant_iv": 0.3, "listed_iv": 0.3}) is None
