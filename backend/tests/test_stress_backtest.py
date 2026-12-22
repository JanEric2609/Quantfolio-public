"""Scenario backtest (L-R1) and the sample behind each tail figure (L-R3)."""
import numpy as np

from app.foundation.factor_stress import factor_report, scenario_backtest
from app.foundation.tail_risk import tail_report, tail_sample


def test_backtest_band_holds_for_a_book_that_follows_the_market():
    rng = np.random.default_rng(1)
    bench = rng.normal(0, 0.012, 1500)
    book = 0.8 * bench + rng.normal(0, 0.003, 1500)
    out = scenario_backtest(list(book), list(bench))
    assert out["days"] == 1250 and 0.86 < out["inside_share"] < 0.94 and out["standard_error"] > 0
    assert out["big_days"] > 0 and out["big_inside"] <= out["big_days"]


def test_backtest_counts_falls_the_model_missed_and_needs_history():
    bench = [0.001, -0.001] * 300 + [-0.03]
    book = [0.0011, -0.0009] * 300 + [-0.09]
    out = scenario_backtest(book, bench)
    assert out["big_days"] == 1 and out["big_falls_worse"] == 1 and out["big_inside"] == 0
    assert scenario_backtest(book[:300], bench[:300]) is None
    assert scenario_backtest([0.0] * 600, [0.0] * 600) is None


def test_factor_report_carries_the_backtest():
    days = [f"d{i:04d}" for i in range(600)]
    rng = np.random.default_rng(2)
    b = rng.normal(0, 0.01, 600)
    bench = dict(zip(days, b.tolist(), strict=True))
    out = factor_report({"a": 1.0}, {"a": bench}, bench, 1000.0)
    assert out["backtest"]["days"] == 350


def test_tail_sample_groups_bad_days_into_spells():
    rs = [0.0] * 100
    for i in (10, 11, 15, 60):
        rs[i] = -0.05
    assert tail_sample(rs, 0.04) == {"days": 4, "spells": 2}
    rng = np.random.default_rng(3)
    report = tail_report(list(rng.normal(0, 0.01, 900)), 1000.0)
    assert report["rows"][0]["tail_days"] > report["rows"][2]["tail_days"] >= report["rows"][2]["tail_spells"] > 0
    assert report["backtest_975"]["days"] == report["backtest_95"]["days"]
