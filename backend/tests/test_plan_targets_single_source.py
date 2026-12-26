"""A1: one source for targets (ADR 0019 §1).

The monthly plan's sleeves are the single place targets come from, and the
drift endpoint reports them.
"""
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.decision import monthly_plan
from app.decision.monthly_plan import evidence_state, plan_settings, sleeve_targets_from
from app.foundation.core.db import Base
from app.foundation.models.entities import User


def _memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


def test_drift_sleeve_targets_equal_plan_sleeve_targets():
    db = _memory_db()
    db.add(User(username="owner", password_hash="x"))
    db.commit()
    user = db.query(User).first()
    assert user is not None
    sleeves = monthly_plan.sleeve_plan(db, user.id)
    expected_targets, _ = sleeve_targets_from(
        plan_settings(db), evidence_state(db),
    )
    assert sleeves["targets"] == expected_targets
    # With no evidence everything stays in the core.
    assert sleeves["targets"] == {"tilt": 0.0, "satellite": 0.0, "core": 100.0}
    assert sleeves["unlocked"] == {"core": True, "tilt": False, "satellite": False}
