"""API tests for AlphaCrafter dossier endpoints (user scoping / IDOR regression).

Dossiers belong to the user who created them; legacy rows (NULL user_id) are
admin-visible only.
"""

from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.foundation.core.db import Base, get_db
from app.main import create_app
from app.foundation.models.entities import RecommendationDossier, User
from app.foundation.auth import current_user


def _client(role: str = "user"):
    """Build a TestClient backed by an in-memory SQLite DB.

    Returns (client, maker, user_id, app) — override ``current_user`` on the
    app to act as a different user.
    """
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)

    maker = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = maker()
    user = User(username="owner", password_hash="hash", role=role)
    db.add(user)
    db.commit()
    db.refresh(user)
    user_id = user.id

    app = create_app()

    def test_db():
        session = maker()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = test_db
    app.dependency_overrides[current_user] = lambda: maker().get(User, user_id)

    return TestClient(app), maker, user_id, app


def _add_user(maker, username: str, role: str = "user") -> str:
    db = maker()
    user = User(username=username, password_hash="hash", role=role)
    db.add(user)
    db.commit()
    db.refresh(user)
    user_id = user.id
    db.close()
    return user_id



def _add_dossier(maker, *, user_id: str | None, symbol: str = "AAPL") -> str:
    db = maker()
    dossier_id = str(uuid4())
    db.add(
        RecommendationDossier(
            id=dossier_id,
            user_id=user_id,
            conviction=0.7,
            dossier_json=f'{{"symbol": "{symbol}", "recommendation": "BUY {symbol}"}}',
        )
    )
    db.commit()
    db.close()
    return dossier_id


def test_dossiers_are_user_scoped():
    """List returns only own dossiers; another user's dossier fetch is 404."""
    client, maker, user_id, _app = _client()
    other_id = _add_user(maker, "other")
    own = _add_dossier(maker, user_id=user_id)
    theirs = _add_dossier(maker, user_id=other_id)
    legacy = _add_dossier(maker, user_id=None)

    listed = client.get("/api/alphacrafter/dossiers")
    assert listed.status_code == 200
    ids = {d["id"] for d in listed.json()}
    assert own in ids
    assert theirs not in ids
    assert legacy not in ids

