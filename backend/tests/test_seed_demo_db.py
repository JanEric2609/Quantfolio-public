import importlib.util
import pathlib
from decimal import Decimal

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.foundation.core.db import Base
from app.foundation.live_positions import combined_positions

_SPEC = importlib.util.spec_from_file_location(
    "seed_demo_db", pathlib.Path(__file__).resolve().parent.parent / "scripts" / "seed_demo_db.py")
seed_demo = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(seed_demo)  # type: ignore[union-attr]


def _memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


def test_demo_seed_gives_a_book_and_is_repeatable():
    from app.foundation.models.entities import User

    db = _memory_db()
    assert seed_demo.seed(db, "demo", "a-demo-password-1") == len(seed_demo.DEMO_POSITIONS)
    assert seed_demo.seed(db, "demo", "a-demo-password-1") == len(seed_demo.DEMO_POSITIONS)
    user = db.query(User).filter(User.username == "demo").one()
    positions = combined_positions(db, user.id, include_unreconciled=True)
    assert len(positions) == len(seed_demo.DEMO_POSITIONS)
    assert sum((p.value for p in positions), Decimal(0)) > 0


def test_demo_seed_refuses_a_non_sqlite_url(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://x/y")
    assert seed_demo.main() == 2
