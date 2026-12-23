import pytest

from app.foundation import auth, auth_sessions, family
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
    auth_sessions.start(db, user.id, "Firefox/1")
    family.reset_family_password(db, user.id, "another-long-pw")
    assert db.query(PasskeyCredential).filter(PasskeyCredential.user_id == user.id).count() == 0
    assert auth_sessions.listing(db, user.id, None) == []


def test_owner_password_reset_drops_passkeys(env):
    import hashlib
    from datetime import UTC, datetime, timedelta

    from app.foundation.models.entities import PasskeyCredential, PasswordResetToken

    db, owner = env
    db.add(PasskeyCredential(user_id=owner.id, credential_id="o1", public_key="k", sign_count=0, name="x"))
    db.add(PasswordResetToken(user_id=owner.id, token_hash=hashlib.sha256(b"tok").hexdigest(), expires_at=datetime.now(UTC) + timedelta(minutes=5)))
    db.commit()
    auth_sessions.start(db, owner.id, "Firefox/1")
    auth.reset_password_with_token(db, "owner", "tok", "new-long-password")
    assert db.query(PasskeyCredential).filter(PasskeyCredential.user_id == owner.id).count() == 0
    assert auth_sessions.listing(db, owner.id, None) == []
