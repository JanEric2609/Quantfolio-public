"""R4: VaR and expected shortfall with bootstrap ranges and a Kupiec backtest."""
import numpy as np
import pytest

from app.foundation import tail_risk as tr
from app.foundation.quant_metrics import historical_cvar, historical_var


def _normal(n=1500, sigma=0.01, seed=3):
    return list(np.random.default_rng(seed).normal(0.0003, sigma, n))


def test_the_point_estimates_are_the_quant_metrics_kernels_and_inside_their_own_interval():
    rs = _normal()
    out = tr.tail_report(rs, 10_000.0)
    row = next(r for r in out["rows"] if r["measure"] == "VaR" and r["confidence"] == 0.95)
    assert row["one_day"] == round(historical_var(rs, 0.95), 4)
    assert row["low"] <= row["one_day"] <= row["high"]
    es = next(r for r in out["rows"] if r["measure"] == "Expected shortfall" and r["confidence"] == 0.95)
    assert es["one_day"] == round(historical_cvar(rs, 0.95), 4) and es["one_day"] >= row["one_day"]
    assert row["one_day_eur"] == pytest.approx(row["one_day"] * 10_000, abs=0.5)


def test_a_short_series_is_refused_not_guessed():
    out = tr.tail_report(_normal(200), 1000.0)
    assert out["available"] is False and "500" in out["reason"]


def test_the_interval_is_wider_for_fewer_observations():
    lo1, hi1 = tr.bootstrap_interval(_normal(600), lambda s: historical_var(s, 0.975))
    lo2, hi2 = tr.bootstrap_interval(_normal(6000), lambda s: historical_var(s, 0.975))
    assert (hi1 - lo1) > (hi2 - lo2)


def test_kupiec_accepts_five_percent_and_rejects_twenty():
    ok = tr.kupiec_pof(50, 1000, 0.05)
    assert ok["p_value"] > 0.9
    bad = tr.kupiec_pof(200, 1000, 0.05)
    assert bad["p_value"] < 0.001
    assert tr.kupiec_pof(0, 0, 0.05) == {"p_value": None}


def test_backtest_of_a_stable_series_breaches_about_five_percent():
    bt = tr.var_backtest(_normal(2500))
    assert bt is not None and bt["days"] == 2250
    assert 0.03 < bt["breaches"] / bt["days"] < 0.07 and bt["p_value"] > 0.01
    assert tr.var_backtest(_normal(300)) is None


def test_a_volatility_jump_makes_the_backtest_fail():
    calm = _normal(1200, 0.005, seed=1)
    wild = list(np.random.default_rng(2).normal(0, 0.03, 400))
    bt = tr.var_backtest(calm + wild)
    assert bt["p_value"] < 0.01 and bt["breaches"] > bt["expected"]


def test_book_tail_risk_builds_a_series_from_weights_with_a_stand_in(monkeypatch):
    from decimal import Decimal
    from types import SimpleNamespace

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.foundation import eur_prices, live_positions
    from app.foundation.core.db import Base

    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    rs = _normal(900)
    from datetime import date, timedelta
    d0 = date(2020, 1, 1)
    rets = {(d0 + timedelta(days=i)).isoformat(): r for i, r in enumerate(rs)}
    pos = [SimpleNamespace(isin="I1", ticker="OWN", value=Decimal("600"), security_type="FUND", key="I1"),
           SimpleNamespace(isin="I2", ticker="NEW", value=Decimal("400"), security_type="FUND", key="I2")]
    monkeypatch.setattr(live_positions, "combined_positions", lambda *a, **k: pos)
    monkeypatch.setattr(live_positions, "asset_type_for", lambda t: "etf")
    monkeypatch.setattr(eur_prices, "benchmark_ticker", lambda db: "BENCH")
    monkeypatch.setattr(eur_prices, "returns_by_date", lambda closes: closes)  # the fake closes below are already returns
    monkeypatch.setattr(eur_prices, "eur_closes", lambda db, sym, days=0, **k: {} if sym == "NEW" else rets)
    out = tr.book_tail_risk(db, "u1")
    assert out["available"] and out["estimate"] is True and out["not_tax_advice"] is True
    assert out["own_history_share"] == 0.6 and out["days"] == 900 and out["uncovered_share"] == 0.0  # NEW has no history: it follows the stand-in index
    monkeypatch.setattr(live_positions, "combined_positions", lambda *a, **k: [])
    assert tr.book_tail_risk(db, "u1")["available"] is False


def test_a_holding_with_no_history_and_no_stand_in_is_reported_as_uncovered(monkeypatch):
    from datetime import date, timedelta
    from decimal import Decimal
    from types import SimpleNamespace

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.foundation import eur_prices, live_positions
    from app.foundation.core.db import Base

    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    d0 = date(2020, 1, 1)
    rets = {(d0 + timedelta(days=i)).isoformat(): r for i, r in enumerate(_normal(900))}
    pos = [SimpleNamespace(isin="I1", ticker="OWN", value=Decimal("750"), security_type="FUND", key="I1"),
           SimpleNamespace(isin="I2", ticker="NEW", value=Decimal("250"), security_type="FUND", key="I2")]
    monkeypatch.setattr(live_positions, "combined_positions", lambda *a, **k: pos)
    monkeypatch.setattr(live_positions, "asset_type_for", lambda t: "etf")
    monkeypatch.setattr(eur_prices, "benchmark_ticker", lambda db: "BENCH")
    monkeypatch.setattr(eur_prices, "returns_by_date", lambda closes: closes)
    # the benchmark and the stand-in have no history, so NEW cannot be followed at all
    monkeypatch.setattr(eur_prices, "eur_closes", lambda db, sym, days=0, **k: rets if sym == "OWN" else {})
    out = tr.book_tail_risk(db, "u1")
    assert out["available"] and out["uncovered_share"] == 0.25 and out["own_history_share"] == 0.75
