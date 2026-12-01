"""Discover track record wiring and config safety (2026-12-01)."""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.decision.discover.config import create_config, validate_config_payload
from datetime import date, timedelta

from app.decision.discover.config_review import _dm_test, _rank_loss_deltas
from app.decision.discover.predictor import store_prediction
from app.decision.discover.skill_snapshot import skill_summary
from app.foundation.core.db import Base
from app.foundation.models.entities import User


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


def test_open_calls_are_listed_with_the_move_since_the_call():
    db = _memory_db()
    u = _user(db)
    store_prediction(
        db, user_id=u.id, run_id="r1", symbol="ASML.AS", isin="NL0010273215", composite_score=0.7,
        signal_breakdown={}, direction_hint="buy", price_at_prediction=100.0,
    )
    db.commit()
    summary = skill_summary(db, u.id)
    assert summary["pending"] == 1 and summary["open_calls"][0]["symbol"] == "ASML.AS"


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


def test_validate_config_payload_accepts_good_and_names_the_bad_field():
    from app.decision.discover.config import DEFAULT_PROMPT_TEMPLATE, DEFAULT_SIGNAL_WEIGHTS

    validate_config_payload("signal_weights", DEFAULT_SIGNAL_WEIGHTS)
    validate_config_payload("prompt_template", DEFAULT_PROMPT_TEMPLATE)
    bad = [
        ("signal_weights", {"weights": {"momentum": 2.0}}, "between 0 and 1"),
        ("signal_weights", {"weights": {**DEFAULT_SIGNAL_WEIGHTS["weights"]}, "threshold_ic_obs": "x"}, "threshold_ic_obs"),
        ("signal_weights", [], "JSON object"),
        ("prompt_template", {"system_prompt": "x" * 30, "temperature": 5, "max_tokens": 4096}, "temperature"),
        ("prompt_template", {"system_prompt": "x" * 30, "temperature": 0.2, "max_tokens": True}, "max_tokens"),
        ("universe", {"universe_max_size": 1800, "min_market_cap_eur": -1, "min_avg_volume": 1}, "min_market_cap_eur"),
    ]
    for kind, payload, needle in bad:
        with pytest.raises(ValueError, match=needle):
            validate_config_payload(kind, payload)


def test_create_config_endpoint_validates_and_creates_a_challenger():
    from fastapi import HTTPException

    from app.interface.api.discover import CreateConfigRequest, create_config_endpoint

    db = _memory_db()
    good = CreateConfigRequest(
        config_type="universe", config_json={"universe_max_size": 1800, "min_market_cap_eur": 1e8, "min_avg_volume": 1e5}
    )
    out = create_config_endpoint(good, db=db, _admin=None)  # type: ignore[arg-type]
    assert out.status == "challenger" and out.source == "manual"
    with pytest.raises(HTTPException) as err:
        create_config_endpoint(CreateConfigRequest(config_type="universe", config_json={}), db=db, _admin=None)  # type: ignore[arg-type]
    assert err.value.status_code == 400


def test_review_runs_per_date_and_the_gate_reads_the_test_p_value():
    from datetime import UTC, datetime

    from app.decision.discover.config import DEFAULT_SIGNAL_WEIGHTS, activate_config
    from app.decision.discover.config_review import apply_multi_testing_correction, evaluate_challengers
    from app.foundation.models.entities import DiscoveryConfig, DiscoveryPrediction

    db = _memory_db()
    u = _user(db)
    champ = DiscoveryConfig(id="c1", config_type="signal_weights", version_label="a", config_json=DEFAULT_SIGNAL_WEIGHTS,
                            status="active", source="system")
    chall = DiscoveryConfig(id="c2", config_type="signal_weights", version_label="b",
                            config_json={"weights": {"risk": 1.0}}, status="challenger", source="manual")
    db.add_all([champ, chall])
    for d in range(8):
        for k in range(6):
            when = datetime(2026, 1, 5, tzinfo=UTC) + timedelta(days=35 * d)
            db.add(DiscoveryPrediction(
                user_id=u.id, run_id=f"r{d}", symbol=f"S{k}", predicted_at=when, horizon_days=21,
                resolve_at=when + timedelta(days=29), conviction=0.5, outcome_status="resolved",
                realised_return=0.01 * k - 0.02, excess_return=0.01 * k - 0.02, config_id="c1",
                features_json={"scores": {
                    "momentum_quality": {"momentum_rank": k / 6},
                    "quant_signals": {"cvar_95_daily": 0.005 * ((k * 5 + d) % 6)},  # risk scrambled against returns
                }},
            ))
    sparse = datetime(2027, 1, 4, tzinfo=UTC)  # a date with too few names is left out of the test
    for k in range(2):
        db.add(DiscoveryPrediction(
            user_id=u.id, run_id="rs", symbol=f"T{k}", predicted_at=sparse, horizon_days=21, resolve_at=sparse,
            conviction=0.5, outcome_status="resolved", realised_return=0.01, excess_return=0.01, config_id="c1",
            features_json={"scores": {"momentum_quality": {"momentum_rank": 0.5}}},
        ))
    db.commit()
    results = evaluate_challengers(db, champ, [chall])
    assert len(results) == 1 and results[0]["dm_dates"] == 8  # the two-name date is dropped
    assert any(abs(x) > 1e-9 for x in results[0]["per_prediction_ic_deltas"])  # the two configs rank differently
    # the gate takes its p-value from the per-date test: a big statistic with a weak test p-value promotes nobody
    weak = [{**results[0], "sharpe_ratio": 9.0, "dm_p_value": 0.2, "brier_avg": 0.1, "champion_brier": 0.2,
             "n_predictions": 48, "per_prediction_ic_deltas": [0.1] * 8}]
    assert apply_multi_testing_correction(weak)["promoted_id"] is None
    assert apply_multi_testing_correction(results)["promoted_id"] is None
    strong = [{**results[0], "sharpe_ratio": 9.0, "dm_p_value": 1e-6, "brier_avg": 0.1, "champion_brier": 0.2,
               "n_predictions": 48, "per_prediction_ic_deltas": [0.1] * 8}]
    assert apply_multi_testing_correction(strong)["promoted_id"] == "c2"
    assert activate_config(db, "c2").status == "active"
