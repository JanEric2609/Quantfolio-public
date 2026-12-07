from datetime import date

import numpy as np
import pandas as pd
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.foundation.core.db import Base
from app.lab.forward_lab import scan_checks as sc


def _memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


def _panel(n_days=120, n_names=40, seed=1):
    rng = np.random.default_rng(seed)
    idx = [d.date().isoformat() for d in pd.bdate_range("2026-01-05", periods=n_days)]
    rets = rng.normal(0, 0.01, (n_days, n_names))
    return pd.DataFrame(100 * np.cumprod(1 + rets, axis=0), index=idx, columns=[f"S{i}" for i in range(n_names)])


def test_tone_that_copies_the_past_move_is_flagged_as_following():
    panel = _panel()
    stamps = [date.fromisoformat(d) for d in panel.index]
    tones = {}
    noise = np.random.default_rng(7)
    for i in range(30, 100):
        past = panel.iloc[i - 1] / panel.iloc[i - 6] - 1.0  # tone = the move before the reading
        tones[stamps[i]] = {c: float(np.tanh(30 * past[c]) + noise.normal(0, 0.3)) for c in panel.columns}
    out = sc.news_follow_check(tones, panel)
    assert out["nights"] > 50
    assert out["ic_past"]["mean"] > 0.6
    assert out["sign_agreement"] > 0.7
    assert abs(out["resid"]["5"]["mean"]) < 0.15


def test_too_few_names_scores_nothing():
    panel = _panel(n_names=10)
    stamps = [date.fromisoformat(d) for d in panel.index]
    out = sc.news_follow_check({stamps[40]: {c: 0.1 * i for i, c in enumerate(panel.columns)}}, panel)
    assert out["nights"] == 0 and out["ic_past"]["mean"] is None


def test_forward_drawdown_is_nonpositive_and_nan_at_the_end():
    bench = pd.Series(np.linspace(100, 80, 60))
    dd = sc.forward_drawdown(bench)
    assert dd.iloc[:-sc.WINDOW].max() <= 0
    assert dd.iloc[-sc.WINDOW:].isna().all()
    assert dd.iloc[0] < -0.05


def test_dispersion_check_and_compute_store_roundtrip():
    panel = _panel(n_days=200)
    real = panel.notna()
    bench = panel.mean(axis=1)
    out = sc.dispersion_check(panel, real, bench, date(2026, 6, 1))
    assert out["latest"]["dispersion"] > 0
    assert out["history"]["dispersion"]["n"] > 100
    db = _memory_db()
    payload = sc.compute(db, panel, real, bench, date(2026, 6, 1))
    sc.store(db, payload)
    db.commit()
    got = sc.stored(db)
    assert got and got["news_follow"]["nights"] == 0 and "dispersion" in got


def test_rising_benchmark_gives_none_not_nan_and_stored_payload_is_finite():
    import json

    panel = _panel(n_days=200)
    real = panel.notna()
    bench = pd.Series(np.linspace(100, 150, 200), index=panel.index)  # never falls: drawdown all zeros
    out = sc.dispersion_check(panel, real, bench, date(2026, 6, 1))
    assert out["history"]["dispersion"]["ic"] is None
    assert out["forward"]["dispersion"]["ic"] is None
    json.dumps(out, allow_nan=False)
    flat = pd.Series(1.0, index=panel.index)
    assert sc._corr(flat, flat) is None
