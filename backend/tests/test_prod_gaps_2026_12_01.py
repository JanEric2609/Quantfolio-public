"""Prod-check gaps of 2026-12-01: reference bars, FX filler, catch-up reasons."""
from datetime import date

import pytest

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


def test_refresh_uses_the_ecb_daily_file_and_counts_unstored_published_rates(monkeypatch):
    from app.foundation import ecb_fx

    table = {date(2026, 12, 2): {"USD": 1.0856, "CHF": 0.9223}, date(2026, 12, 3): {"USD": 1.0827, "CHF": 0.9187}}
    monkeypatch.setattr(ecb_fx, "fetch_recent_table", lambda: table)
    monkeypatch.setattr(ecb_fx, "ecb_eur_per_unit_exact", lambda c, d: pytest.fail("the per-currency API must not be asked"))
    db = _memory_db()
    out = refresh_fx_rates(db, today=date(2026, 12, 3), days=2)
    from app.foundation.models.entities import FxRate

    got = {(r.base, r.date): float(r.rate) for r in db.query(FxRate)}
    assert abs(got[("USD", date(2026, 12, 3))] - 1 / 1.0827) < 1e-6 and abs(got[("CHF", date(2026, 12, 2))] - 1 / 0.9223) < 1e-6
    assert out["missing"] == 0 and "GBP" in out["skipped"]  # not in the file: named, not counted as missing


def test_a_published_rate_that_cannot_be_stored_is_counted_missing(monkeypatch):
    from app.foundation import ecb_fx, fx_rates

    monkeypatch.setattr(ecb_fx, "fetch_recent_table", lambda: {date(2026, 12, 3): {"USD": 1.08}})
    monkeypatch.setattr(fx_rates, "upsert_rate", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("db")))
    out = refresh_fx_rates(_memory_db(), today=date(2026, 12, 3), days=1)
    assert out["written"] == 0


def test_ecb_daily_file_is_parsed_into_a_table_and_an_outage_gives_an_empty_one(monkeypatch):
    from app.foundation import ecb_fx

    xml = (
        "<Cube><Cube time='2026-12-03'><Cube currency='USD' rate='1.0827'/><Cube currency='CHF' rate='0.9187'/></Cube>"
        "<Cube time='2026-12-02'><Cube currency='USD' rate='1.0856'/></Cube></Cube>"
    )

    class _Client:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, url):
            if ecb_fx.ECB_DAILY_URL not in url or _Client.down:
                raise RuntimeError("503")
            return type("R", (), {"text": xml, "raise_for_status": lambda self: None})()

    _Client.down = False
    monkeypatch.setattr(ecb_fx.httpx, "Client", _Client)
    table = ecb_fx.fetch_recent_table()
    assert table[date(2026, 12, 3)] == {"USD": 1.0827, "CHF": 0.9187} and table[date(2026, 12, 2)] == {"USD": 1.0856}
    _Client.down = True
    assert ecb_fx.fetch_recent_table() == {}
