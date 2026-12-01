"""Branch coverage for the 2026-12-01 prod-gap fixes: exact ECB fixings, FX job, reference bars, catch-up reasons."""
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.foundation import bar_catch_up, ecb_fx, fx_rates, price_backfill
from app.foundation.core.db import Base


def _memory_db():
    from conftest import _create_ormless_tables

    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    _create_ormless_tables(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


class _Sched:
    def __init__(self):
        self.calls = []

    def add_job(self, fn, **kw):
        self.calls.append((fn, kw))

        class _J:
            id = kw.get("id")

        return _J()


def test_ecb_exact_never_carries_an_earlier_day(monkeypatch):
    monkeypatch.setattr(ecb_fx, "_year", lambda ccy, year, needed=None: {date(2026, 11, 27): 1.25})
    assert ecb_fx.ecb_eur_per_unit_exact("EUR", date(2026, 12, 1)) == 1.0
    assert ecb_fx.ecb_eur_per_unit_exact("usd", date(2026, 11, 27)) == 0.8
    assert ecb_fx.ecb_eur_per_unit_exact("USD", date(2026, 11, 30)) is None  # no fixing that day: omitted, not carried


def test_refresh_fx_survives_fetch_and_store_failures(monkeypatch):
    db = _memory_db()

    def fetch(ccy, day):
        if ccy == "USD":
            raise RuntimeError("provider down")
        return 0.9

    out = fx_rates.refresh_fx_rates(db, today=date(2026, 12, 1), days=1, rate_fn=fetch)
    assert "USD" in out["skipped"] and out["written"] > 0

    def boom(*a, **k):
        raise RuntimeError("db")

    monkeypatch.setattr(fx_rates, "upsert_rate", boom)
    out = fx_rates.refresh_fx_rates(db, today=date(2026, 12, 1), days=1, rate_fn=lambda c, d: 0.9)
    assert out["written"] == 0


def _run_registered(monkeypatch, register):
    """Register a job on a fake scheduler and return what its closure returns (the tracker is bypassed)."""
    box: dict = {}
    monkeypatch.setattr("app.foundation.jobs._track_job", lambda _name, fn: box.update(fn()))
    sched = _Sched()
    register(sched)
    sched.calls[0][0]()
    return box


def test_fx_job_verdicts(monkeypatch):
    from app.worker import register_fx_rates_job

    db = _memory_db()
    monkeypatch.setattr("app.worker.SessionLocal", lambda: db)
    monkeypatch.setattr(fx_rates, "refresh_fx_rates", lambda _db: {"written": 0, "currencies": 1, "skipped": ["USD"]})
    assert _run_registered(monkeypatch, register_fx_rates_job)["status"] == "failed"
    monkeypatch.setattr(fx_rates, "refresh_fx_rates", lambda _db: {"written": 4, "currencies": 1, "skipped": []})
    assert _run_registered(monkeypatch, register_fx_rates_job)["status"] == "ok"


def test_reference_symbols_pending_close_and_failure(monkeypatch):
    db = _memory_db()
    answers = {"SPY": {"success": True}, "QQQ": {"success": False, "pending_close": True},
               "^GSPC": {"success": False, "message": "No data returned"}, "^NDX": {"success": False}}
    monkeypatch.setattr(price_backfill, "_backfill_symbol_guarded", lambda _d, _i, s, _n: answers[s])
    monkeypatch.setattr(price_backfill, "DataIngester", lambda _db: object())
    out = price_backfill.backfill_reference_symbols(db)
    assert (out["succeeded"], out["pending_close"], out["failed"]) == (1, 1, 2)
    assert out["failures"]["^NDX"] == "no data"


def test_refresh_all_user_prices_feeds_references_and_contains_their_failure(monkeypatch):
    db = _memory_db()
    monkeypatch.setattr("app.foundation.core.db.SessionLocal", lambda: db)
    monkeypatch.setattr(price_backfill, "backfill_reference_symbols", lambda _db: {"failed": 0, "failures": {}})
    assert price_backfill.refresh_all_user_prices()["references"] == {"failed": 0, "failures": {}}

    def boom(_db):
        raise RuntimeError("provider")

    monkeypatch.setattr(price_backfill, "backfill_reference_symbols", boom)
    assert "references" not in price_backfill.refresh_all_user_prices()


def test_price_backfill_job_degrades_on_reference_failure(monkeypatch):
    from app.worker import register_price_backfill_daily_job

    db = _memory_db()
    seen = {}
    monkeypatch.setattr(
        "app.foundation.price_backfill.refresh_all_user_prices",
        lambda: {"succeeded": 3, "total": 3, "failed": 0, "user_results": {},
                 "references": {"failures": {"^GSPC": "No data returned"}}},
    )
    monkeypatch.setattr("app.foundation.core.db.SessionLocal", lambda: db)
    monkeypatch.setattr("app.worker._refresh_regime_index_bars", lambda _db: {})
    monkeypatch.setattr("app.foundation.jobs._track_job", lambda _name, fn: seen.update(fn()))
    sched = _Sched()
    register_price_backfill_daily_job(sched)
    sched.calls[0][0]()
    assert seen["status"] == "degraded" and "^GSPC" in seen["reason"]


def test_catch_up_counts_reason_tail_not_prefix():
    db = _memory_db()
    today = datetime.now(UTC)
    old = today - timedelta(days=4)
    db.execute(text(
        "INSERT INTO bar_prices (symbol, ts, open, high, low, close, volume, currency, provider) "
        "VALUES ('AAA', :ts, 1, 1, 1, 1, 1, 'USD', 't')"), {"ts": old})
    db.commit()

    def ingest(symbol, start):
        return {"success": False, "message": "pinned provider yfinance failed (no fallback mid-series): HTTP 429"}

    report = bar_catch_up.catch_up_lagging_bars(db, now=today, ingest=ingest)
    assert report["still_lagging"] == 1 and report["reasons"] == {"HTTP 429": 1}
