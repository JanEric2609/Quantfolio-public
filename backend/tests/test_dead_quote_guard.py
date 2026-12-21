"""A live quote that is a flat line with no volume must not replace the bar the fund actually traded at."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from conftest import _memory_db
from sqlalchemy import text

from app.foundation import market
from app.foundation.models.entities import PriceCache


def _bar(db, symbol: str, close: float, days_ago: int = 1) -> None:
    ts = (datetime.now(UTC) - timedelta(days=days_ago)).replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=None)
    db.execute(
        text("INSERT INTO bar_prices (symbol, ts, open, high, low, close, volume, currency, provider) "
             "VALUES (:s, :ts, :c, :c, :c, :c, 10, 'EUR', 'eod')"),
        {"s": symbol, "ts": ts, "c": close},
    )
    db.commit()


class _Registry:
    def __init__(self, close, volume):
        self.live = {"close": Decimal(str(close)), "volume": volume, "currency": "EUR", "source": "yfinance",
                     "date": datetime.now(UTC).date()}

    def get_quote(self, ticker):
        return {"ok": True, "data": self.live, "provider": "yfinance"}


def _quote(monkeypatch, db, close, volume):
    monkeypatch.setattr(market, "build_provider_registry", lambda _db: _Registry(close, volume))
    return market.quote(db, "LWLD.PA")


def test_a_flat_quote_with_no_volume_far_from_the_last_bar_is_replaced_by_the_bar(monkeypatch):
    db = _memory_db()
    _bar(db, "LWLD.PA", 5.15)
    result = _quote(monkeypatch, db, 5.526, Decimal("0"))
    assert result["price"] == 5.15 and result["stale"] is True and "no volume" in result["message"]
    assert db.query(PriceCache).count() == 0  # the dead quote is not cached


def test_a_traded_quote_or_one_near_the_bar_stands(monkeypatch):
    db = _memory_db()
    _bar(db, "LWLD.PA", 5.15)
    assert _quote(monkeypatch, db, 5.526, Decimal("1200"))["price"] == 5.526  # real volume: a real move
    db2 = _memory_db()
    _bar(db2, "LWLD.PA", 5.15)
    assert _quote(monkeypatch, db2, 5.16, Decimal("0"))["price"] == 5.16  # no volume but within 2 %


def test_without_a_recent_bar_the_quote_stands(monkeypatch):
    db = _memory_db()
    assert _quote(monkeypatch, db, 5.526, Decimal("0"))["price"] == 5.526  # no bar at all
    db2 = _memory_db()
    _bar(db2, "LWLD.PA", 5.15, days_ago=30)
    assert _quote(monkeypatch, db2, 5.526, Decimal("0"))["price"] == 5.526  # bar too old to judge by
