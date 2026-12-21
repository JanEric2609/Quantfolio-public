from datetime import date

import numpy as np
import pandas as pd

from app.lab.forward_lab import regime_rule as rr


def _bench(n=400, crash_at=300):
    rng = np.random.default_rng(3)
    r = rng.normal(0.0006, 0.006, n)
    r[crash_at:crash_at + 40] = rng.normal(-0.01, 0.015, 40)
    idx = [d.date().isoformat() for d in pd.bdate_range("2025-01-02", periods=n)]
    return pd.Series(100 * np.cumprod(1 + r), index=idx)


def _vix(bench, crash_at=300):
    v = pd.Series(15.0, index=bench.index)
    v.iloc[crash_at + 5:crash_at + 45] = 32.0
    return v


def test_rule_flags_on_vix_spike_or_deep_drawdown():
    b = _bench()
    flags = rr.rule_flags(b, _vix(b))
    assert not flags.iloc[:200].any()
    assert flags.iloc[310]
    only_dd = rr.rule_flags(b, pd.Series(15.0, index=b.index))
    assert only_dd.iloc[:200].sum() == 0


def test_vix_is_carried_at_most_five_days():
    b = _bench()
    v = pd.Series({b.index[100]: 40.0})
    flags = rr.rule_flags(b, v)
    assert flags.iloc[100] and flags.iloc[105] and not flags.iloc[107]


def test_overlay_acts_on_next_day_and_cuts_fall():
    b = _bench()
    flag = rr.rule_flags(b, _vix(b))
    over = rr.overlay_returns(b, flag)
    plain = b.pct_change().dropna()
    first = flag.index[flag].tolist()[0]
    nxt = b.index[list(b.index).index(first) + 1]
    assert abs(over[nxt] - plain[nxt] * rr.OVERLAY_WEIGHT) < 1e-12
    assert over.min() >= plain.min() * 0.99 or over.cumsum().min() > plain.cumsum().min()


def test_compare_collects_until_enough_common_days_then_reports():
    b = _bench()
    vix = _vix(b)
    labels = {d: "bull" for d in b.index[-30:]}
    assert rr.compare(b, vix, labels, date(2026, 12, 14))["status"] == "collecting"
    labels = {d: ("bear" if 305 <= i < 345 else "bull") for i, d in enumerate(b.index) if i >= 200}
    out = rr.compare(b, vix, labels, date(2026, 6, 1))
    assert out["status"] == "ok"
    assert out["common"]["rule"]["days_flagged"] > 0
    assert out["common"]["agreement"] > 0.7
    assert out["common"]["rule"]["overlay_max_drawdown"] >= out["common"]["buy_hold"]["max_drawdown"]


def test_alarm_quality_counts_hits_false_alarms_and_pending():
    import pandas as pd

    from app.lab.forward_lab import regime_rule as rr

    n = 120
    idx = [f"d{i:03d}" for i in range(n)]
    close = [100.0] * n
    for i in range(11, 20):  # a real fall of 10 % right after the first alarm (day 10)
        close[i] = 90.0
    flag = [False] * n
    flag[10] = True        # alarm 1: hit
    flag[50] = True        # alarm 2: nothing follows -> false alarm
    flag[n - 3] = True     # alarm 3: fewer than 21 days left -> pending
    bench = pd.Series(close, index=idx)
    out = rr.alarm_quality(bench, pd.Series(flag, index=idx))
    assert (out["alarms"], out["hits"], out["false_alarms"], out["pending"]) == (3, 1, 1, 1)
    assert out["hit_rate"] == 0.5
    assert abs(out["false_alarms_per_year"] - 1 / (n / 252)) < 1e-9


def test_alarm_quality_with_no_alarms_has_no_rate():
    import pandas as pd

    from app.lab.forward_lab import regime_rule as rr

    bench = pd.Series([100.0] * 30, index=[f"d{i:02d}" for i in range(30)])
    out = rr.alarm_quality(bench, pd.Series([False] * 30, index=bench.index))
    assert out["alarms"] == 0 and out["hit_rate"] is None
