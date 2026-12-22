"""Sign-ins: idle timeout, session list, sign out everywhere (roadmap L-U4)."""
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.foundation import auth_sessions
from app.foundation.auth import login_tracker
from app.foundation.core.db import Base, get_db
from app.foundation.core.security import create_token, hash_password, limiter
from app.foundation.models.entities import LoginSession, User
from app.main import app

NOW = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)


def _memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


def _user(db, name="owner"):
    user = User(username=name, password_hash=hash_password("Password123!"), session_version=0, role="admin")
    db.add(user)
    db.commit()
    return user


def test_idle_and_old_sign_ins_end_and_use_keeps_one_alive():
    db = _memory_db()
    user = _user(db)
    sid = auth_sessions.start(db, user.id, "Mozilla/5.0 (Windows NT 10.0) Chrome/130", now=NOW)
    assert auth_sessions.listing(db, user.id, sid, now=NOW)[0]["device"] == "Chrome on Windows"
    assert auth_sessions.check(db, user.id, sid, now=NOW + timedelta(hours=11))
    assert auth_sessions.check(db, user.id, sid, now=NOW + timedelta(hours=22))  # used at hour 11, so not idle
    assert not auth_sessions.check(db, user.id, sid, now=NOW + timedelta(hours=25))  # older than a day
    other = auth_sessions.start(db, user.id, None, now=NOW)
    assert not auth_sessions.check(db, user.id, other, now=NOW + timedelta(hours=13))  # idle
    assert not auth_sessions.check(db, "someone-else", other, now=NOW)
    auth_sessions.start(db, user.id, "", now=NOW + timedelta(days=3))  # sweeps the dead rows
    assert db.query(LoginSession).count() == 1


def test_list_and_sign_out_everywhere():
    db = _memory_db()
    user = _user(db)
    app.dependency_overrides[get_db] = lambda: db
    login_tracker.clear("owner")
    limiter.reset()
    try:
        here, there = TestClient(app, base_url="https://testserver"), TestClient(app, base_url="https://testserver")
        for client in (here, there):
            assert client.post("/api/auth/login", json={"username": "owner", "password": "Password123!"}).status_code == 200
        rows = here.get("/api/auth/sessions").json()
        assert len(rows) == 2 and sum(r["current"] for r in rows) == 1

        assert there.post("/api/auth/logout").status_code == 200  # this device only
        assert here.get("/api/auth/me").status_code == 200
        assert len(here.get("/api/auth/sessions").json()) == 1

        legacy = TestClient(app, base_url="https://testserver")
        legacy.cookies.set("quantfolio_session", create_token(user.id, {"username": "owner", "session_version": 0}))
        assert legacy.get("/api/auth/me").status_code == 200  # a token from before sessions had ids

        assert here.post("/api/auth/sessions/end-all").status_code == 200
        assert here.get("/api/auth/me").status_code == 401
        assert legacy.get("/api/auth/me").status_code == 401
        assert db.query(LoginSession).count() == 0
    finally:
        app.dependency_overrides.pop(get_db, None)
