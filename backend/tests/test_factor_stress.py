"""R5 v1: per-holding market sensitivity and the everything-at-once case."""
from datetime import date, timedelta

import numpy as np
import pytest

from app.foundation import factor_stress as fs


def _days(n=600):
    d0 = date(2020, 1, 1)
    return [(d0 + timedelta(days=i)).isoformat() for i in range(n)]


def _bench(n=600, seed=1):
    r = np.random.default_rng(seed).normal(0, 0.01, n)
    return dict(zip(_days(n), r, strict=True))


def test_sensitivity_recovers_the_slope_and_refuses_short_or_flat_data():
    b = _bench()
    half = {d: 0.5 * v for d, v in b.items()}
    assert fs.market_sensitivity(half, b) == pytest.approx(0.5, abs=1e-9)
    assert fs.market_sensitivity({d: 2 * v for d, v in b.items()}, b) == pytest.approx(2.0, abs=1e-9)
    assert fs.market_sensitivity(dict(list(half.items())[:100]), b) is None
    assert fs.market_sensitivity(half, {d: 0.0 for d in b}) is None


def test_market_fall_uses_each_holdings_own_sensitivity():
    b = _bench()
    series = {"A": {d: 1.0 * v for d, v in b.items()}, "B": {d: 0.5 * v for d, v in b.items()}}
    out = fs.factor_report({"A": 0.5, "B": 0.5}, series, b, 10_000.0)
    m = out["market"]
    assert m["book_sensitivity"] == 0.75 and m["covered_share"] == 1.0
    assert [r["loss_eur"] for r in m["rows"]] == [750.0, 1500.0, 2250.0]


def test_everything_at_once_equals_the_measured_tail_for_one_holding_and_exceeds_it_when_diversified():
    b = _bench(seed=1)
    other = _bench(seed=2)
    one = fs.factor_report({"A": 1.0}, {"A": b}, b, 1000.0)["everything_at_once"]
    assert one["together_pct"] == one["measured_pct"] and one["diversification_worth_pct"] == 0.0
    two = fs.factor_report({"A": 0.5, "B": 0.5}, {"A": b, "B": other}, b, 1000.0)["everything_at_once"]
    assert two["together_pct"] > two["measured_pct"] and two["diversification_worth_pct"] > 0.1


def test_no_history_means_unavailable():
    assert fs.factor_report({"A": 1.0}, {"A": {}}, {}, 1000.0) == {"available": False, "reason": "Not enough price history."}
    assert fs.factor_report({}, {}, {}, 1000.0)["available"] is False


def test_gatherer_marks_estimate_and_handles_an_empty_book(monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.foundation import tail_risk
    from app.foundation.core.db import Base

    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    b = _bench(700)
    monkeypatch.setattr(tail_risk, "book_return_inputs", lambda *_: {
        "ok": True, "total": 5000.0, "weights": {"A": 1.0}, "series": {"A": b}, "own_keys": {"A"}, "bench": b})
    out = fs.book_factor_stress(db, "u1")
    assert out["available"] and out["estimate"] is True and out["not_tax_advice"] is True and out["own_history_share"] == 1.0
    monkeypatch.setattr(tail_risk, "book_return_inputs", lambda *_: {"ok": False, "reason": "No synced securities yet."})
    assert fs.book_factor_stress(db, "u1")["available"] is False
