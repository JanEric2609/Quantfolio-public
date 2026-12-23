import numpy as np
import pandas as pd
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.foundation import quant_metrics as qm
from app.foundation.core.db import Base
from app.lab.evidence_gate.admission import backtest_admission
from app.lab.quant_lab.pooled_ml import _card
from app.lab.quant_lab.strategy_backtest import _judged_excess


def _memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


def test_near_duplicate_trials_still_count_in_full_at_the_gate():
    db = _memory_db()
    series = np.random.default_rng(1).normal(size=60).tolist()
    for i in range(6):
        qm.record_trial(db, "backtest", f"k{i}", {"series": series}, config_hash=f"h{i}")
    db.commit()
    assert qm.effective_n_trials(db, ["backtest"]) == 1
    assert backtest_admission(db, series, families=["backtest"]).n_trials == 6


def test_sharpe_haircut_cuts_weak_results_harder_than_strong_ones():
    weak = qm.sharpe_haircut(0.3, 10, 50) / 0.3
    strong = qm.sharpe_haircut(1.5, 10, 50) / 1.5
    assert weak < 0.2 < 0.7 < strong < 1.0
    assert qm.sharpe_haircut(1.0, 10, 1) == pytest.approx(1.0)
    assert qm.sharpe_haircut(-0.4, 10, 50) == -0.4


def test_fixed_b_needs_more_than_normal():
    lags = qm.fixed_b_lags(1000)
    assert lags == 42
    assert qm.fixed_b_critical(lags, 1000) > 2.0
    card = _card("ridge", pd.Series(np.random.default_rng(2).normal(0.02, 0.1, 1000), index=pd.bdate_range("2020-01-01", periods=1000)))
    assert card.lags_fixed_b == 42 and card.nw_lags < 42 and card.crit_fixed_b > 1.96 and card.t_fixed_b != 0.0


def test_a_rule_that_trades_rarely_is_judged_monthly():
    days = pd.bdate_range("2020-01-01", "2021-12-31")
    rng = np.random.default_rng(3)
    hold = pd.Series(100 * np.cumprod(1 + rng.normal(0, 0.01, len(days))), index=days)
    strat = pd.Series(100 * np.cumprod(1 + rng.normal(0, 0.01, len(days))), index=days)
    label, per_year, excess = _judged_excess(strat, hold, 4.0)
    assert (label, per_year, len(excess)) == ("monthly", 12, 24)
    assert _judged_excess(strat, hold, 30.0)[0] == "weekly"
    assert _judged_excess(strat, hold, 80.0)[0] == "daily"


def test_a_start_on_a_period_end_adds_no_empty_period():
    days = pd.bdate_range("2020-01-31", "2020-04-30")
    unit = pd.Series(np.linspace(100, 110, len(days)), index=days)
    _, _, excess = _judged_excess(unit, pd.Series(100.0, index=days), 4.0)
    assert len(excess) == 3 and (excess > 0).all()
