"""Prod-check gaps of 2026-12-01: reference bars, FX filler, catch-up reasons."""
from datetime import date

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.foundation import price_backfill
from app.foundation.core.db import Base
from app.foundation.fx_rates import refresh_fx_rates
from app.foundation.models.entities import FxRate, ListingCurrency


def _memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


def test_refresh_fx_rates_stores_weekdays_and_names_unpublished():
    db = _memory_db()
    db.add(ListingCurrency(symbol="X.L", currency="GBp", source="t"))
    db.add(ListingCurrency(symbol="Y", currency="XXX", source="t"))
    db.commit()

    def fake(ccy, day):
        return None if ccy == "XXX" else 0.9

    out = refresh_fx_rates(db, today=date(2026, 12, 1), days=7, rate_fn=fake)  # Tuesday
    assert "XXX" in out["skipped"] and "USD" not in out["skipped"]
    rows = db.query(FxRate).filter(FxRate.base == "USD").all()
    assert {r.date.weekday() < 5 for r in rows} == {True}
    assert len(rows) == 5  # 1 Dec back to 25 Nov: five weekdays
    assert all(r.quote == "EUR" for r in rows)
    assert db.query(FxRate).filter(FxRate.base == "GBP").count() == 5  # GBp folded into GBP


def test_reference_symbols_fed_and_failure_named(monkeypatch):
    db = _memory_db()
    seen = []

    def fake(_db, _ing, symbol, _days):
        seen.append(symbol)
        return {"success": symbol != "^GSPC", "message": "No data returned"}

    monkeypatch.setattr(price_backfill, "_backfill_symbol_guarded", fake)
    monkeypatch.setattr(price_backfill, "DataIngester", lambda _db: object())
    out = price_backfill.backfill_reference_symbols(db)
    assert seen == list(price_backfill.REFERENCE_SYMBOLS)
    assert out["failed"] == 1 and out["failures"] == {"^GSPC": "No data returned"}
