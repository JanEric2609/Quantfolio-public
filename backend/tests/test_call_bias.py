from datetime import date, timedelta

import numpy as np

from app.decision import call_bias as cb
from app.decision.trade_check import call_bias_summary
from app.foundation.models.entities import PaperTradeCheck


def test_empty_and_unresolved_calls_are_counts_only():
    out = cb.compute([])
    assert out["calls"] == 0 and out["buy_share"] is None and out["call_hit_rate"] is None
    out = cb.compute([(date(2026, 1, 5), "buy", None), (date(2026, 1, 5), "sell", None)])
    assert out["calls"] == 2 and out["resolved_calls"] == 0 and out["buy_share"] == 0.5


def test_calls_that_move_together_show_a_design_effect():
    rng = np.random.default_rng(1)
    calls = []
    for i in range(30):
        shared = rng.normal(0, 0.05)  # the whole day's calls share one shock
        for _ in range(6):
            calls.append((date(2026, 1, 1) + timedelta(days=i), "buy", shared + rng.normal(0.002, 0.005)))
    out = cb.compute(calls)
    assert out["days"] == 30 and out["enough"] is True
    assert out["icc"] > 0.8
    assert abs(out["call_t"]) > abs(out["day_t"])
    assert out["design_effect"] > 2


def test_independent_calls_have_design_effect_near_one():
    rng = np.random.default_rng(2)
    calls = [(date(2026, 1, 1) + timedelta(days=i // 5), "buy", rng.normal(0.01, 0.05)) for i in range(150)]
    out = cb.compute(calls)
    assert out["icc"] < 0.2 and out["design_effect"] < 2


def _check(day, side, ra, rb, resolved=True, tid="t"):
    return PaperTradeCheck(
        trade_id=tid, portfolio_id="p", traded_on=day, ticker="X", side=side, notional_eur=100.0, p_source="x",
        mean_abs_excess=0.0, edge_eur=0.0, verdict="pass", reason="", horizon_end=day + timedelta(days=30),
        asset_return=ra, benchmark_return=rb, resolved=resolved,
    )


def test_summary_signs_a_sell_and_skips_unresolved():
    d = date(2026, 1, 5)
    rows = [_check(d, "buy", 0.05, 0.01), _check(d, "sell", 0.05, 0.01), _check(d, "buy", 0.1, 0.0, resolved=False)]
    out = call_bias_summary(rows)
    assert out["calls"] == 3 and out["resolved_calls"] == 2
    assert out["call_hit_rate"] == 0.5  # the buy beat the index, the sell did not
    assert round(out["buy_share"], 2) == 0.67
