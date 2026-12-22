"""L-E12: a price from the future must be refused by the data layer, not left for a gate to catch."""
from datetime import UTC, datetime, timedelta

import pandas as pd
from sqlalchemy import text

from app.foundation import market
from app.foundation.data_backbone.ingest import DataIngester
from app.foundation.models.entities import PriceCache
from conftest import _memory_db


def _days():
    today = datetime.now(UTC).date()
    return today - timedelta(days=1), today + timedelta(days=30)


def test_price_cache_refuses_a_future_close():
    db = _memory_db()
    past, future = _days()
    written = market._upsert_prices(db, "ORACLE", [
        {"date": past, "close": 10.0, "currency": "EUR"}, {"date": future, "close": 99.0, "currency": "EUR"},
    ])
    assert written == 1
    assert [r.date for r in db.query(PriceCache).all()] == [past]
    market._upsert_price(db, "ORACLE", {"date": future, "close": 99.0, "currency": "EUR"})
    assert db.query(PriceCache).count() == 1


def test_bar_prices_refuses_a_future_bar():
    db = _memory_db()
    past, future = _days()
    df = pd.DataFrame([
        {"symbol": "ORACLE", "ts": pd.Timestamp(d), "open": c, "high": c, "low": c, "close": c, "volume": 1,
         "currency": "EUR", "provider": "test"}
        for d, c in ((past, 10.0), (future, 99.0))
    ])
    DataIngester(db)._upsert_bars(df, "test")
    assert [r[0] for r in db.execute(text("SELECT close FROM bar_prices"))] == [10.0]
