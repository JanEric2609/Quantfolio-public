from datetime import date, timedelta

import numpy as np

from app.foundation.factor_stress import MIN_NEIGHBOURS, factor_report, neighbour_windows, reverse_stress


def _series(seed: int, n: int = 1500) -> tuple[dict[str, dict[str, float]], list[str]]:
    rng = np.random.default_rng(seed)
    days = [(date(2018, 1, 1) + timedelta(days=i)).isoformat() for i in range(n)]
    market = rng.normal(0, 0.01, n)
    market[500:560] = rng.normal(-0.006, 0.03, 60)  # one rough spell
    a = market + rng.normal(0, 0.002, n)
    b = 0.5 * market + rng.normal(0, 0.002, n)
    return {"A": dict(zip(days, a.tolist())), "B": dict(zip(days, b.tolist()))}, days


def test_conditional_moves_add_up_to_the_target_loss():
    series, _ = _series(1)
    out = reverse_stress({"A": 0.6, "B": 0.4}, series, 10_000.0, {"A": "World fund"})
    assert out is not None
    for s in out["scenarios"]:
        assert abs(sum(r["loss_eur"] for r in s["rows"]) - s["loss_eur"]) < 1.0
        assert s["rows"][0]["name"] == "World fund" and s["rows"][0]["move"] < -s["loss"]


def test_past_windows_are_shown_only_with_enough_separate_ones():
    series, days = _series(2)
    r = np.array([[series["A"][d], series["B"][d]] for d in days])
    found = neighbour_windows(r, np.array([0.6, 0.4]), 0.90)
    assert len(found) == 0
    out = reverse_stress({"A": 0.6, "B": 0.4}, series, 10_000.0)
    assert out is not None
    for s in out["scenarios"]:
        assert (s["rows"][0]["seen_move"] is not None) == (s["windows"] >= MIN_NEIGHBOURS)


def test_too_little_history_gives_nothing():
    full, days = _series(3)
    series = {k: {d: v[d] for d in days[:100]} for k, v in full.items()}
    assert reverse_stress({"A": 1.0}, series, 1000.0) is None
    assert factor_report({"A": 1.0}, series, series["A"], 1000.0)["available"] is False
