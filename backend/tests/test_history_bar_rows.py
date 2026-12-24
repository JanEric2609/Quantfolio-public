"""market.history reads bar_prices rows itself; an unreadable row must fall back to the price cache, not raise."""
from datetime import UTC, date, datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.foundation import market
from app.foundation.core.db import Base
from app.foundation.models.entities import PriceCache


def _memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


def test_an_unreadable_bar_falls_back_to_the_cached_price(monkeypatch):
    db = _memory_db()
    today = date.today()
    db.add(PriceCache(ticker="SAP.DE", date=today, close=7, fetched_at=datetime.now(UTC), source="test"))
    db.commit()
    monkeypatch.setattr(
        market.BarStore, "get_bar_rows",
        lambda *_a, **_k: [("not a time", 1.0, 1.0, 1.0, 1.0, 1, "EUR", "test")],
    )
    assert [r["close"] for r in market.history(db, "SAP.DE", allow_live=False)] == [7.0]
