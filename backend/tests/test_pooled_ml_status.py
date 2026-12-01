"""GET /api/quant/factors/pooled-ml and the small edge cases of the pooled study helpers."""
import json

import pandas as pd
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.foundation.core.db import Base
from app.foundation.models.entities import QuantMlModel
from app.interface.api.quant.factors import pooled_ml_status
from app.lab.quant_lab import pooled_ml


def _memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


class _User:
    id = "u1"


def _row(db, status, error=None, metrics=None, raw_metrics=None):
    db.add(QuantMlModel(
        user_id="u1", name=pooled_ml.POOLED_MODEL_NAME, kind="lgbm", status=status,
        error_message=error, feature_schema_version=pooled_ml.POOLED_SCHEMA_VERSION,
        metrics_json=raw_metrics if raw_metrics is not None else json.dumps(metrics or {}),
    ))
    db.commit()


def test_status_before_any_run():
    assert pooled_ml_status(db=_memory_db(), _user=_User()) == {"trained": False}


def test_status_rejected_run_reports_reason_and_study():
    db = _memory_db()
    _row(db, "rejected", error="edge over best single feature", metrics={"served": {"passed": False}})
    out = pooled_ml_status(db=db, _user=_User())
    assert out["trained"] is True and out["served"] is False
    assert out["reason"] == "edge over best single feature"
    assert out["study"] == {"served": {"passed": False}}
    assert out["trained_at"]


def test_status_completed_run_is_served_and_bad_json_is_empty_study():
    db = _memory_db()
    _row(db, "completed", raw_metrics="{not json")
    out = pooled_ml_status(db=db, _user=_User())
    assert out["served"] is True and out["study"] == {}


def test_incremental_empty_frame_and_too_few_dates():
    idx = pd.MultiIndex.from_product([pd.date_range("2024-01-01", periods=2), ["A", "B"]], names=["date", "symbol"])
    frame = pd.DataFrame({**{n: 0.0 for n in pooled_ml.FEATURES}, "label_raw": 0.0}, index=idx)
    served = pd.Series([0.1, 0.2], index=pd.date_range("2024-01-01", periods=2))
    assert pooled_ml.incremental_vs_parents(frame, served, idx) == {}


def test_rank_autocorrelation_short_history_is_none():
    idx = pd.MultiIndex.from_product([pd.date_range("2024-01-01", periods=3), ["A", "B", "C"]], names=["date", "symbol"])
    assert pooled_ml.rank_autocorrelation(pd.Series(range(9), index=idx)) is None
