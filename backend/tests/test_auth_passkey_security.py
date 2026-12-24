"""Regression tests for passkey authentication security fixes.

Covers three previously-exploitable weaknesses in app/api/auth.py:
  1. authenticate/verify issued a session cookie without a WebAuthn assertion
     when ``credential`` was omitted (account takeover from a known credential_id).
  2. authenticate/options enumerated every user's credential_id when called
     without a username (unauthenticated credential-id disclosure).
  3. logout only cleared the cookie; a captured JWT stayed valid until expiry.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.foundation.core.db import Base, get_db
from app.foundation.core.security import create_token, hash_password
from app.foundation.models.entities import PasskeyCredential, User
from app.foundation import auth as auth_service


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, autoflush=False, autocommit=False)()
    yield session
    session.close()


@pytest.fixture
def client(db):
    from app.main import app

    app.dependency_overrides[get_db] = lambda: db
    yield TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides.pop(get_db, None)


def test_authenticate_verify_rejects_missing_assertion(client, db):
    """Omitting ``credential`` must NOT issue a session — the core bypass."""
    user = User(username="victim", password_hash=hash_password("Password123!"))
    db.add(user)
    db.commit()
    credential = PasskeyCredential(
        user_id=user.id, credential_id="known-cred-id", public_key="key", sign_count=0
    )
    db.add(credential)
    db.commit()

    challenge = "attacker-challenge"
    auth_service.challenge_store.put(challenge, {"kind": "authenticate", "user_id": None})

    resp = client.post(
        "/api/auth/passkey/authenticate/verify",
        json={"credential_id": "known-cred-id", "challenge": challenge, "sign_count": 999},
    )

    assert resp.status_code == 400
    assert "set-cookie" not in {k.lower() for k in resp.headers}


def test_authenticate_options_without_username_leaks_no_credentials(client, db):
    """No username → empty allowCredentials, never a dump of all users' ids."""
    for name in ("alice", "bob"):
        u = User(username=name, password_hash=hash_password("Password123!"))
        db.add(u)
        db.commit()
        db.add(PasskeyCredential(user_id=u.id, credential_id=f"{name}-cred", public_key="k"))
        db.commit()

    resp = client.post("/api/auth/passkey/authenticate/options", json={})

    assert resp.status_code == 200
    assert resp.json().get("allowCredentials", []) == []


def test_logout_revokes_outstanding_sessions(client, db):
    """A token captured before logout must be rejected afterwards."""
    user = User(
        username="owner", password_hash=hash_password("Password123!"), session_version=0
    )
    db.add(user)
    db.commit()

    login = client.post(
        "/api/auth/login", json={"username": "owner", "password": "Password123!"}
    )
    assert login.status_code == 200

    captured = client.cookies.get("quantfolio_session")
    assert captured
    logout = client.post("/api/auth/logout")
    assert logout.status_code == 200

    client.cookies.set("quantfolio_session", captured)
    assert client.get("/api/auth/me").status_code == 401


def test_registration_asks_for_a_discoverable_passkey(client, db):
    """The sign-in sends no credential ids, so a passkey the device cannot find by itself is useless."""
    user = User(username="phone", password_hash=hash_password("Password123!"))
    db.add(user)
    db.commit()
    client.cookies.set(auth_service.COOKIE_NAME, create_token(user.id, {"username": "phone", "session_version": 0}))
    r = client.post("/api/auth/passkey/register/options", json={})
    assert r.status_code == 200, r.text
    assert r.json()["authenticatorSelection"]["residentKey"] == "required"
    # The checks refuse a passkey whose owner was not verified, so the device must be asked to.
    assert r.json()["authenticatorSelection"]["userVerification"] == "required"
    r = client.post("/api/auth/passkey/authenticate/options", json={})
    assert r.json()["userVerification"] == "required"
