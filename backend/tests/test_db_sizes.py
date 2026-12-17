"""Database size by table (L2)."""
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.foundation import db_sizes
from app.foundation.core.db import Base
from app.foundation.models.entities import User


def _memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


def test_sqlite_lists_the_fullest_tables_first():
    db = _memory_db()
    db.add_all([User(username=f"u{i}", password_hash="x") for i in range(3)])
    db.commit()
    out = db_sizes.table_sizes(db, limit=2)
    assert out["engine"] == "sqlite" and out["total_bytes"] > 0
    assert len(out["tables"]) == 2 and out["tables"][0] == {"name": "users", "rows": 3, "bytes": None}
    assert out["note"]


def test_postgres_branch_reads_the_statistics_views():
    db = MagicMock()
    db.get_bind.return_value.dialect.name = "postgresql"
    db.execute.return_value.all.return_value = [("news_wire_items", 1200, 5_000_000), ("bars", None, None)]
    db.execute.return_value.scalar.return_value = 9_000_000
    out = db_sizes.table_sizes(db)
    assert out["engine"] == "postgresql" and out["total_bytes"] == 9_000_000
    assert out["tables"][0] == {"name": "news_wire_items", "rows": 1200, "bytes": 5_000_000}
    assert out["tables"][1] == {"name": "bars", "rows": 0, "bytes": 0}


def test_endpoint_needs_a_session_and_returns_the_sizes():
    from app.foundation.auth import current_user
    from app.foundation.core.db import get_db
    from app.main import app

    assert TestClient(app).get("/api/status/db-sizes").status_code in (401, 403)
    db = _memory_db()
    app.dependency_overrides[current_user] = lambda: object()
    app.dependency_overrides[get_db] = lambda: db
    try:
        body = TestClient(app).get("/api/status/db-sizes").json()
    finally:
        app.dependency_overrides.clear()
    assert body["engine"] == "sqlite" and isinstance(body["tables"], list)
