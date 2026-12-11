from datetime import UTC, datetime, timedelta

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.foundation import deploy_report as dr
from app.foundation.core.db import Base
from app.foundation.models.entities import AppError
from app.foundation.settings import upsert_public_settings

NOW = datetime(2026, 12, 11, 12, tzinfo=UTC)


def _memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


def _beat(db, started, beat_at, jobs=3):
    upsert_public_settings(db, {"worker_heartbeat_json": {
        "started_at": started.isoformat(), "beat_at": beat_at.isoformat(), "jobs": [{"id": f"j{i}"} for i in range(jobs)]}})


def test_worker_must_have_restarted_after_the_deploy_and_beaten_recently():
    db = _memory_db()
    assert dr.worker_check(db, NOW, None)["ok"] is False  # no heartbeat
    _beat(db, NOW - timedelta(hours=5), NOW - timedelta(minutes=1))
    assert dr.worker_check(db, NOW, since=NOW - timedelta(minutes=10))["ok"] is False  # started before the deploy
    _beat(db, NOW - timedelta(minutes=5), NOW - timedelta(minutes=1))
    assert dr.worker_check(db, NOW, since=NOW - timedelta(minutes=10))["ok"] is True
    _beat(db, NOW - timedelta(minutes=5), NOW - timedelta(minutes=30))
    assert dr.worker_check(db, NOW, since=None)["ok"] is False  # stale beat


def test_only_errors_first_seen_since_the_deploy_count():
    db = _memory_db()
    db.add(AppError(fingerprint="old", source="api", kind="ValueError", message="m", location="x",
                    first_seen=NOW - timedelta(days=2), last_seen=NOW))
    db.add(AppError(fingerprint="new", source="api", kind="KeyError", message="m", location="y",
                    first_seen=NOW - timedelta(minutes=3), last_seen=NOW))
    db.commit()
    check = dr.error_check(db, since=NOW - timedelta(minutes=10), now=NOW)
    assert check["ok"] is False and "KeyError" in check["detail"] and "ValueError" not in check["detail"]


def test_report_formats_ok_and_warn_lines_and_skips_postgres_checks_on_sqlite():
    db = _memory_db()
    report = dr.build_report(db, since=None, now=NOW)
    names = [c["name"] for c in report["checks"]]
    assert "idle sessions" not in names and "migrations" in names
    text = dr.format_report(report)
    assert text.startswith("Deploy report") and "worker" in text
