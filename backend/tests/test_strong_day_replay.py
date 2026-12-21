"""Pins the arithmetic of scripts/strong_day_replay.py (the pre-stated primary arm must not drift silently)."""
from __future__ import annotations

import importlib.util
import json
from datetime import timedelta
from pathlib import Path


def _load():
    spec = importlib.util.spec_from_file_location(
        "strong_day_replay", Path(__file__).resolve().parents[1] / "scripts" / "strong_day_replay.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


mod = _load()
from datetime import datetime  # noqa: E402


def _day(d, closes):
    t0 = datetime(d.year, d.month, d.day, 9, 30, tzinfo=mod.NY)
    return [{"t": t0 + timedelta(minutes=30 * i), "c": c} for i, c in enumerate(closes)]


def _history(n=24):
    """n flat sessions whose closes alternate +-1 %, so sigma is about 0.01. Returns (bars, last close, next date)."""
    bars, level, d = [], 100.0, datetime(2026, 1, 5).date()
    for i in range(n):
        level *= 1.01 if i % 2 else 0.99
        bars += _day(d, [level] * 13)
        d += timedelta(days=1)
        while d.weekday() > 4:
            d += timedelta(days=1)
    return bars, level, d


def _closes(level, r_decide, r_confirm, tail):
    # 13 bars: 09:30 flat, 10:00 = r_decide, 10:30 = r_confirm, then tail (10 bars)
    return [level, level * (1 + r_decide), level * (1 + r_confirm)] + [level * (1 + x) for x in tail]


def test_confirmed_strong_day_enters_in_direction_at_1030_close():
    bars, level, d = _history()
    bars += _day(d, _closes(level, 0.02, 0.02, [0.02, 0.021, 0.022, 0.023] + [0.024] * 6))
    res = mod.run(bars, cost_bp=3.0)
    assert [(x[0], x[1]) for x in res["primary"]] == [(d, 1)]
    assert [x[0] for x in res["all_days"]][-1] == d
    # no stop hit on a rising tail: flat at the 15:30 close, so gross move from the entry minus the cost
    assert abs(res["primary"][0][2] - (((level * 1.024) / (level * 1.02) - 1) * 1e4 - 3.0)) < 1e-6


def test_move_that_gives_back_more_than_a_quarter_is_not_primary():
    bars, level, d = _history()
    bars += _day(d, _closes(level, 0.02, 0.012, [0.012] * 10))
    res = mod.run(bars, 3.0)
    assert res["primary"] == []
    assert res["all_days"][-1][0] == d and res["fade"] and res["fade"][-1][1] == -1


def test_short_on_a_strong_down_day():
    bars, level, d = _history()
    bars += _day(d, _closes(level, -0.02, -0.02, [-0.025] * 10))
    res = mod.run(bars, 3.0)
    assert [(x[0], x[1]) for x in res["primary"]] == [(d, -1)] and res["primary"][0][2] > 0


def test_stop_and_trailing_stop_fill_at_worse_of_level_and_close():
    assert abs(mod.trade([100.5, 98.0], 100.0, 1, 0.01) - (-0.02)) < 1e-12       # gapped through the stop: bar close
    assert abs(mod.trade([99.2, 99.0], 100.0, 1, 0.01) - (-0.01)) < 1e-12  # -0.8 % holds, then -1 % fills at the stop
    assert abs(mod.trade([101.5, 100.2], 100.0, 1, 0.01) - 0.002) < 1e-12  # trailed to +0.005, close 0.002 is worse
    assert abs(mod.trade([101.2, 99.0], 100.0, -1, 0.01) - (-0.012)) < 1e-12  # short stopped on a gap up: the bar close


def test_session_missing_the_last_bar_is_skipped():
    bars, level, d = _history()
    bars += _day(d, _closes(level, 0.02, 0.02, [0.02] * 9))  # 12 bars: no 15:30
    res = mod.run(bars, 3.0)
    assert all(x[0] != d for x in res["all_days"])


def test_cli_accepts_the_dump_shape(tmp_path, monkeypatch, capsys):
    bars, level, d = _history()
    bars += _day(d, _closes(level, 0.02, 0.02, [0.021] * 10))
    dump = {"SPY": [{"t": b["t"].isoformat(), "c": str(b["c"])} for b in bars]}
    p = tmp_path / "bars.json"
    p.write_text(json.dumps(dump))
    monkeypatch.setattr("sys.argv", ["x", "--bars", str(p)])
    mod.main()
    out = json.loads(capsys.readouterr().out)
    assert out["SPY"]["primary"]["n"] == 1 and out["pooled"]["primary"]["n"] == 1


def test_follow_90_baseline_enters_at_1100_in_the_direction_of_the_move_on_any_day():
    bars, level, d = _history()
    # a weak +0.4 % day (not strong): the baseline still follows it from the 11:00 close (index 3)
    bars += _day(d, _closes(level, 0.004, 0.004, [0.005, 0.006, 0.006, 0.006, 0.006, 0.006, 0.006, 0.006, 0.006, 0.006]))
    res = mod.run(bars, 3.0)
    assert res["primary"] == [] or res["primary"][-1][0] != d
    last = res["follow_90"][-1]
    assert last[0] == d and last[1] == 1
    assert abs(last[2] - (((level * 1.006) / (level * 1.005) - 1) * 1e4 - 3.0)) < 1e-6
