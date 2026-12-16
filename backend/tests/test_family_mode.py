import pytest
from fastapi.testclient import TestClient

from app.foundation import auth, family
from app.foundation.core.db import get_db
from app.foundation.core.security import hash_password
from app.foundation.models.entities import User
from app.main import app
from conftest import _memory_db


@pytest.fixture()
def env():
    db = _memory_db()
    app.dependency_overrides[get_db] = lambda: db
    owner = User(username="owner", password_hash=hash_password("owner-password"), role="admin")
    db.add(owner)
    db.commit()
    yield db, owner
    app.dependency_overrides.clear()


def _client(db, user):
    c = TestClient(app)
    from app.foundation.core.security import create_token

    c.cookies.set(auth.COOKIE_NAME, create_token(user.id, {"username": user.username, "session_version": user.session_version or 0}))
    return c


def test_is_allowed_is_fail_closed():
    assert family.is_allowed("GET", "/api/portfolio/holdings")
    assert family.is_allowed("DELETE", "/api/portfolio/holdings/abc")
    assert not family.is_allowed("POST", "/api/portfolio/holdings/abc")
    assert not family.is_allowed("GET", "/api/settings")
    assert not family.is_allowed("GET", "/api/portfolio/accounts")
    assert not family.is_allowed("GET", "/api/market/providers/status")


def test_owner_creates_family_user_and_data_stays_separate(env):
    db, owner = env
    oc = _client(db, owner)
    r = oc.post("/api/family/users", json={"username": "mum", "password": "mum-password-1", "language": "de"})
    assert r.status_code == 200 and r.json()["language"] == "de"
    mum = db.query(User).filter_by(username="mum").one()
    assert mum.role == "family"
    mc = _client(db, mum)
    h = mc.post("/api/portfolio/holdings", json={"ticker": "IWDA.AS", "name": "MSCI World", "asset_type": "etf", "quantity": 3, "avg_buy_price": 80})
    assert h.status_code in (200, 201), h.text
    assert len(mc.get("/api/portfolio/holdings").json()) == 1
    assert oc.get("/api/portfolio/holdings").json() == []


def test_family_user_cannot_reach_owner_endpoints(env):
    db, owner = env
    user = family.create_family_user(db, "dad", "dad-password-1")
    c = _client(db, user)
    for method, path in [("get", "/api/settings"), ("get", "/api/family/users"), ("get", "/api/desk/status"), ("get", "/api/portfolio/accounts")]:
        assert getattr(c, method)(path).status_code in (403, 404), path
    assert c.get("/api/family/users").status_code == 403


def test_preferences_roundtrip_and_limits(env):
    db, owner = env
    user = family.create_family_user(db, "mum", "mum-password-1", "de")
    c = _client(db, user)
    p = c.get("/api/me").json()["preferences"]
    assert p["language"] == "de" and p["ui_mode"] == "simple" and not p["onboarded"]
    p = c.put("/api/me/preferences", json={"sections": ["watchlist", "bogus"], "onboarded": True}).json()
    assert p["sections"] == ["overview", "watchlist"] and p["onboarded"]
    assert c.put("/api/me/preferences", json={"ui_mode": "full"}).status_code == 403
    assert c.put("/api/me/preferences", json={"language": "fr"}).status_code == 422
    me = c.get("/api/me").json()
    assert me["role"] == "family"


def test_owner_defaults_unchanged(env):
    db, owner = env
    p = family.get_preferences(db, owner)
    assert p["ui_mode"] == "full" and p["onboarded"] and "learn" in p["sections"]
    oc = _client(db, owner)
    assert oc.put("/api/me/preferences", json={"language": "de"}).json()["language"] == "de"


def test_admin_manages_only_family_accounts(env):
    db, owner = env
    oc = _client(db, owner)
    u = family.create_family_user(db, "mum", "mum-password-1")
    assert oc.post(f"/api/family/users/{u.id}/password", json={"password": "new-password-2"}).status_code == 200
    assert oc.post(f"/api/family/users/{owner.id}/password", json={"password": "new-password-2"}).status_code == 404
    assert oc.delete(f"/api/family/users/{owner.id}").status_code == 404
    assert oc.delete(f"/api/family/users/{u.id}").status_code == 200
    assert [x["username"] for x in oc.get("/api/family/users").json()] == []
    with pytest.raises(Exception):
        family.create_family_user(db, "owner", "whatever-123")


def test_blank_username_is_rejected(env):
    db, owner = env
    oc = _client(db, owner)
    r = oc.post("/api/family/users", json={"username": "   ", "password": "long-password-1"})
    assert r.status_code == 422
