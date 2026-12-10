import numpy as np
import pandas as pd

from app.lab.forward_lab import etf_rules as er


def _series(returns, start="2024-01-02"):
    idx = pd.bdate_range(start, periods=len(returns))
    return pd.Series(100 * np.cumprod(1 + np.asarray(returns)), index=[d.date().isoformat() for d in idx])


def _crash_series():
    rng = np.random.default_rng(1)
    up = rng.normal(0.0012, 0.005, 420)
    down = rng.normal(-0.008, 0.015, 60)
    flat = rng.normal(0.0, 0.01, 60)
    return _series(np.concatenate([up, down, flat]))


def test_month_end_positions_are_last_trading_days_of_completed_months():
    days = ["2026-01-29", "2026-01-30", "2026-02-02", "2026-02-27", "2026-03-02"]
    assert er.month_end_positions(days) == [1, 3]


def test_no_weight_without_history():
    s = _series([0.001] * 100)
    assert er.target_weight("volctl", s, 50, []) is None


def test_sma10_is_in_in_uptrend_and_out_after_crash():
    risk = _crash_series()
    days = [str(d) for d in risk.index]
    ends = er.month_end_positions(days)
    me = [float(risk.iloc[i]) for i in ends]
    early = [k for k, p in enumerate(ends) if p >= er.MOM_LONG][:3]
    assert er.target_weight("sma10", risk, ends[early[-1]], me[:early[-1] + 1]) == 1.0
    assert er.target_weight("sma10", risk, ends[-2], me[:len(ends) - 1]) == 0.0


def test_volctl_never_exceeds_one_and_shrinks_with_vol():
    calm = _series(np.random.default_rng(2).normal(0.0004, 0.004, 400))
    wild = _series(np.random.default_rng(2).normal(0.0004, 0.03, 400))
    assert er.target_weight("volctl", calm, 350, []) == 1.0
    assert 0 < er.target_weight("volctl", wild, 350, []) < 0.5


def test_rules_reduce_drawdown_in_a_crash_and_report_forward_split():
    risk = _crash_series()
    cash = _series([0.00005] * len(risk))
    out = er.evaluate(risk, cash, start=pd.Timestamp(risk.index[-30]).date())
    hist = out["history"]
    assert hist["sma10"]["max_drawdown"] > hist["buy_hold"]["max_drawdown"]
    assert hist["volctl"]["ann_vol"] < hist["buy_hold"]["ann_vol"]
    assert 0 < out["forward"]["sma10"]["days"] <= 30
    assert set(out["weights_now"]) == set(er.RULES)


def test_missing_cash_leg_is_zero_percent_not_an_error():
    risk = _crash_series()
    r, w = er.rule_returns("sma10", risk, None)
    assert len(r) > 0 and w in (0.0, 1.0)
