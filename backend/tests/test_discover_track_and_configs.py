"""Discover track record wiring and config safety (2026-12-01)."""
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.decision.discover.config import create_config, validate_config_payload
from datetime import date, timedelta

from app.decision.discover.config_review import _dm_test, _rank_loss_deltas
from app.decision.discover.predictor import store_prediction
from app.decision.discover.skill_snapshot import skill_summary
from app.foundation.core.db import Base
from app.foundation.models.entities import Signal, User


def _memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


def _user(db):
    from uuid import uuid4

    u = User(id=uuid4().hex, username=f"u_{uuid4().hex[:8]}", password_hash="x")
    db.add(u)
    db.commit()
    return u


def test_discover_call_is_recorded_as_a_signal_and_listed_as_open_call():
    db = _memory_db()
    u = _user(db)
    pred = store_prediction(
        db, user_id=u.id, run_id="r1", symbol="ASML.AS", isin="NL0010273215", composite_score=0.7,
        signal_breakdown={}, direction_hint="buy", price_at_prediction=100.0,
    )
    db.commit()
    sig = db.scalar(select(Signal).where(Signal.evidence_ref == f"discover:{pred.id}"))
    assert sig is not None and sig.strategy_id == "discover" and sig.direction == "long"
    assert float(sig.conviction) == pytest.approx(0.7)
    summary = skill_summary(db, u.id)
    assert summary["pending"] == 1 and summary["open_calls"][0]["symbol"] == "ASML.AS"


def test_advisor_sleeve_predictions_are_not_double_counted_as_discover_signals():
    db = _memory_db()
    u = _user(db)
    store_prediction(
        db, user_id=u.id, run_id="r1", symbol="SAP.DE", composite_score=0.5, signal_breakdown={},
        portfolio_id="p1", strategy_id="s1",
    )
    db.commit()
    assert db.scalars(select(Signal)).first() is None


def _dates(n_dates, per_date):
    return [date(2026, 1, 5) + timedelta(days=30 * k) for k in range(n_dates) for _ in range(per_date)]


def test_rank_loss_ignores_a_constant_and_a_date_varying_level_shift():
    n_dates, per = 6, 10
    dates = _dates(n_dates, per)
    returns = [((i * 7) % per) / 100 + (0.05 if (i // per) % 2 else -0.05) for i in range(n_dates * per)]
    champ = [((i * 7) % per) / per for i in range(n_dates * per)]
    constant = [c + 0.2 for c in champ]
    by_date = [c + (1.0 if (i // per) % 2 else 0.0) for i, c in enumerate(champ)]  # high on the up dates only
    for shifted in (constant, by_date):
        deltas, _ = _rank_loss_deltas(champ, shifted, returns, dates)
        assert len(deltas) == n_dates and all(abs(d) < 1e-12 for d in deltas)


def test_rank_loss_rewards_a_better_ranking_and_the_test_sees_it():
    n_dates, per = 8, 10
    dates = _dates(n_dates, per)
    returns = [(i % per) + 0.01 * (i // per) for i in range(n_dates * per)]
    champ = [(per - 1 - i % per) + 0.01 * (i // per) for i in range(n_dates * per)]
    better = [(i % per) + 0.003 * (i // per) for i in range(n_dates * per)]
    deltas, positions = _rank_loss_deltas(champ, better, returns, dates)
    assert all(d > 0 for d in deltas)
    out = _dm_test([d + 0.001 * k for k, d in enumerate(deltas)], positions)
    assert out["stat"] is not None and out["stat"] > 3


def test_validate_config_payload():
    validate_config_payload("universe", {"universe_max_size": 1800, "min_market_cap_eur": 2.5e8, "min_avg_volume": 1e5})
    for kind, bad in [
        ("universe", {"universe_max_size": 5, "min_market_cap_eur": 0, "min_avg_volume": 0}),
        ("signal_weights", {"weights": {"nonsense": 1.0}}),
        ("signal_weights", {"weights": {"momentum": 0.2}}),
        ("prompt_template", {"system_prompt": "", "temperature": 0.2, "max_tokens": 4096}),
        ("mystery", {}),
    ]:
        with pytest.raises(ValueError):
            validate_config_payload(kind, bad)
