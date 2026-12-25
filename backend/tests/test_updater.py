"""In-app updater (ADR 0030): admin gate, mode whitelist, busy refusal, audit, status reading."""

import json
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.foundation import app_updater
from app.foundation.core.db import Base


def _memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


def _client(db, role="admin"):
    from app.foundation.auth import current_user
    from app.foundation.core.db import get_db
    from app.foundation.models.entities import User
    from app.main import app

    user = User(username=f"u-{role}", password_hash="x", role=role)
    db.add(user)
    db.commit()
    db.refresh(user)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[current_user] = lambda: user
    return TestClient(app)


def _clear():
    from app.main import app

    app.dependency_overrides.clear()


def test_not_installed(monkeypatch, tmp_path):
    monkeypatch.setenv("QUANTFOLIO_UPDATER_DIR", str(tmp_path / "missing"))
    db = _memory_db()
    c = _client(db)
    try:
        assert c.get("/api/admin/updater").json()["state"] == "not_installed"
        assert c.post("/api/admin/updater/run", json={"mode": "check"}).status_code == 409
    finally:
        _clear()


def test_non_admin_refused(monkeypatch, tmp_path):
    monkeypatch.setenv("QUANTFOLIO_UPDATER_DIR", str(tmp_path))
    (tmp_path / "inbox").mkdir()
    db = _memory_db()
    c = _client(db, role="user")
    try:
        assert c.get("/api/admin/updater").status_code == 403
        assert c.post("/api/admin/updater/run", json={"mode": "check"}).status_code == 403
    finally:
        _clear()


def test_run_writes_request_audits_and_blocks_second(monkeypatch, tmp_path):
    from app.foundation.models.entities import AuditLog

    monkeypatch.setenv("QUANTFOLIO_UPDATER_DIR", str(tmp_path))
    (tmp_path / "inbox").mkdir()
    db = _memory_db()
    c = _client(db)
    try:
        assert c.post("/api/admin/updater/run", json={"mode": "rm -rf /"}).status_code == 422
        r = c.post("/api/admin/updater/run", json={"mode": "update"})
        assert r.status_code == 202 and r.json()["state"] == "queued"
        req = json.loads((tmp_path / "inbox" / "request.json").read_text())
        assert req["mode"] == "update" and len(req["id"]) == 32
        assert c.post("/api/admin/updater/run", json={"mode": "check"}).status_code == 409
        assert db.query(AuditLog).filter_by(event_type="updater_requested").count() == 1
    finally:
        _clear()


def test_state_reads_status_and_stale_running(monkeypatch, tmp_path):
    monkeypatch.setenv("QUANTFOLIO_UPDATER_DIR", str(tmp_path))
    (tmp_path / "inbox").mkdir()
    now = datetime.now(UTC)
    (tmp_path / "status.json").write_text(json.dumps({"state": "running", "started_at": now.isoformat()}))
    assert app_updater.current_state()["busy"] is True
    old = (now - timedelta(hours=2)).isoformat()
    (tmp_path / "status.json").write_text(json.dumps({"state": "running", "started_at": old}))
    assert app_updater.current_state()["busy"] is False
    (tmp_path / "status.json").write_text(json.dumps({"state": "failed", "message": "x"}))
    assert app_updater.current_state()["state"] == "failed"
    (tmp_path / "status.json").write_text("not json")
    assert app_updater.current_state()["status"] is None
    (tmp_path / "inbox" / "request.json").write_text(json.dumps({"requested_at": (now - timedelta(hours=1)).isoformat()}))
    assert app_updater.current_state()["busy"] is False
    import pytest

    with pytest.raises(ValueError):
        app_updater.request_run("bogus", "u")


def test_progress_is_reported_and_stale_or_old_runs_are_dropped(monkeypatch, tmp_path):
    monkeypatch.setenv("QUANTFOLIO_UPDATER_DIR", str(tmp_path))
    (tmp_path / "inbox").mkdir()
    now = datetime.now(UTC)

    def write(name, **data):
        (tmp_path / name).write_text(json.dumps(data))

    # A console run (no request, no running status) still shows as busy with its step.
    write("progress.json", state="running", step="web_build", updated_at=now.isoformat())
    state = app_updater.current_state()
    assert state["busy"] is True and state["progress"]["step"] == "web_build"
    # A status finished after the last step wins.
    write("status.json", state="failed", finished_at=(now + timedelta(seconds=5)).isoformat())
    assert app_updater.current_state()["busy"] is False
    # Progress left over from an earlier run is not the current one.
    write("status.json", state="running", started_at=(now + timedelta(seconds=5)).isoformat())
    assert app_updater.current_state()["progress"] is None
    (tmp_path / "status.json").unlink()
    write("progress.json", state="running", step="code", updated_at=(now - timedelta(hours=1)).isoformat())
    assert app_updater.current_state()["progress"] is None
    assert app_updater.current_state()["busy"] is False
