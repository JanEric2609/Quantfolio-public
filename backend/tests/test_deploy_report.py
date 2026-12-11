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


def test_parse_accepts_naive_and_rejects_garbage():
    assert dr._parse("2026-12-11T10:00:00").tzinfo is not None
    assert dr._parse("not a time") is None


def test_migration_check_returns_a_named_check_even_on_a_fresh_database():
    check = dr.migration_check(_memory_db())
    assert check["name"] == "migrations" and isinstance(check["ok"], bool)


def test_attention_check_has_no_error_items_on_an_empty_database():
    check = dr.attention_check(_memory_db())
    assert check["name"] == "control center" and isinstance(check["ok"], bool)


def test_postgres_checks_count_idle_sessions_and_lock_waits():
    class _Dialect:
        name = "postgresql"

    class _Bind:
        dialect = _Dialect()

    class _Result:
        def __init__(self, n):
            self.n = n

        def scalar(self):
            return self.n

    class _Db:
        def __init__(self):
            self.answers = iter([2, 0])

        def get_bind(self):
            return _Bind()

        def execute(self, *_a, **_k):
            return _Result(next(self.answers))

    idle, locks = dr.postgres_checks(_Db())
    assert idle["ok"] is False and "2 idle" in idle["detail"]
    assert locks["ok"] is True


def test_main_prints_the_report_and_notifies_when_asked(monkeypatch, capsys):
    db = _memory_db()
    sent = {}

    class _Session:
        def __enter__(self):
            return db

        def __exit__(self, *_a):
            return False

    import app.foundation.core.db as core_db
    import app.foundation.notify as notify

    monkeypatch.setattr(core_db, "SessionLocal", lambda: _Session())
    monkeypatch.setattr(notify, "alert_owners", lambda _db, **kw: sent.update(kw))
    code = dr.main(["--since", "2026-12-11T10:00:00", "--notify"])
    assert "Deploy report" in capsys.readouterr().out
    assert code in (0, 1) and sent["source"] == "deploy" and sent["title"] == "Deploy report"
