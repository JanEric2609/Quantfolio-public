import pytest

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


def test_family_allow_list_ignores_trailing_newline_and_reset_drops_passkeys(env):
    from app.foundation.models.entities import PasskeyCredential

    db, _ = env
    assert not family.is_allowed("GET", "/api/me\n")
    assert not family.is_allowed("DELETE", "/api/portfolio/holdings/abc\n/x")
    user = family.create_family_user(db, "mama", "long-enough-pw")
    db.add(PasskeyCredential(user_id=user.id, credential_id="c1", public_key="k", sign_count=0, name="x"))
    db.commit()
    family.reset_family_password(db, user.id, "another-long-pw")
    assert db.query(PasskeyCredential).filter(PasskeyCredential.user_id == user.id).count() == 0

def test_family_risk_views_read_only_the_callers_own_book(env):
    db, owner = env
    assert family.is_allowed("GET", "/api/portfolio/xray")
    assert family.is_allowed("GET", "/api/portfolio/stress")
    assert not family.is_allowed("POST", "/api/portfolio/stress")
    mum = family.create_family_user(db, "mum", "mum-password-1")
    mc = _client(db, mum)
    r = mc.post("/api/portfolio/holdings", json={"ticker": "IWDA.AS", "name": "MSCI World", "asset_type": "etf", "quantity": 3, "avg_buy_price": 80})
    assert r.status_code in (200, 201), r.text
    assert mc.get("/api/portfolio/xray").status_code == 200
    stress = mc.get("/api/portfolio/stress")
    assert stress.status_code == 200
    assert stress.json().get("estimate") is True and stress.json().get("not_tax_advice") is True
    # The owner holds nothing of their own here, so their X-ray stays empty.
    assert _client(db, owner).get("/api/portfolio/xray").json()["available"] is False
    assert "risk" in family.SECTIONS and "risk" not in family.DEFAULT_SECTIONS


def test_owner_password_reset_drops_passkeys(env):
    import hashlib
    from datetime import UTC, datetime, timedelta

    from app.foundation.models.entities import PasskeyCredential, PasswordResetToken

    db, owner = env
    db.add(PasskeyCredential(user_id=owner.id, credential_id="o1", public_key="k", sign_count=0, name="x"))
    db.add(PasswordResetToken(user_id=owner.id, token_hash=hashlib.sha256(b"tok").hexdigest(), expires_at=datetime.now(UTC) + timedelta(minutes=5)))
    db.commit()
    auth.reset_password_with_token(db, "owner", "tok", "new-long-password")
    assert db.query(PasskeyCredential).filter(PasskeyCredential.user_id == owner.id).count() == 0
