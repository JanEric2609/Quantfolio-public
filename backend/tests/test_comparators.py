from datetime import date, timedelta

import numpy as np

from app.foundation import comparators
from app.foundation.comparators import comparator_indexes, mix_levels


def _closes(seed: int, vol: float, n: int = 200) -> dict[str, float]:
    days = [(date.today() - timedelta(days=n - i)).isoformat() for i in range(n)]
    prices = 100 * np.cumprod(1 + np.random.default_rng(seed).normal(0.0004, vol, n))
    return dict(zip(days, prices.tolist()))


def test_calmer_version_takes_less_risk_and_never_borrows():
    days, mix, calm = mix_levels([_closes(1, 0.02), _closes(2, 0.02), _closes(3, 0.02)])
    moves = lambda s: np.diff(s) / s[:-1]
    m, c = moves(np.array(mix)), moves(np.array(calm))
    assert len(days) == 200 and c[100:].std() < m[100:].std()
    assert np.all(np.abs(c) <= np.abs(m) + 1e-12)


def test_indexes_start_at_100_and_need_every_asset(monkeypatch):
    series = {s: _closes(i, 0.01) for i, s in enumerate(comparators.UCITS_MIX)}
    monkeypatch.setattr("app.foundation.eur_prices.eur_closes", lambda db, symbol, **_: series[symbol])
    wanted = sorted(series["EUNL.DE"])[-20:]
    out = comparator_indexes(None, wanted)  # type: ignore[arg-type]
    assert out["ucits_mix"][0] == 100.0 and out["calm_mix"][0] == 100.0 and len(out["ucits_mix"]) == 20
    series["PPFB.DE"] = {}
    assert comparator_indexes(None, wanted)["ucits_mix"] == [None] * 20  # type: ignore[arg-type]
    assert comparator_indexes(None, [])["calm_mix"] == []  # type: ignore[arg-type]


def test_as_of_is_the_last_day_all_three_funds_have_a_close(monkeypatch):
    series = {s: _closes(i, 0.01) for i, s in enumerate(comparators.UCITS_MIX)}
    last = sorted(series["EUNL.DE"])
    del series["PPFB.DE"][last[-1]]
    monkeypatch.setattr("app.foundation.eur_prices.eur_closes", lambda db, symbol, **_: series[symbol])
    assert comparator_indexes(None, last[-5:])["as_of"] == last[-2]  # type: ignore[arg-type]
