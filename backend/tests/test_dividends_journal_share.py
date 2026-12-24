"""F3 dividend calendar, F4 trade journal, and the position-share chip (roadmap 2026-12-09)."""
from __future__ import annotations

import threading
from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.foundation import dividend_calendar as dc
from app.foundation import trade_journal as tj
from app.foundation.core.db import Base
from app.foundation.models.entities import ActivityLedgerEntry, DkbAccount, DkbPosition, Holding, Portfolio, User
from app.foundation.position_share import position_share

TODAY = date(2026, 12, 10)


def _memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


def _user_with_depot(db, positions):
    user = User(id=str(uuid4()), username=f"u_{uuid4().hex[:8]}", password_hash="x")
    db.add(user)
    db.flush()
    depot = DkbAccount(user_id=user.id, type="depot", balance=Decimal(0))
    db.add(depot)
    db.flush()
    for isin, ticker, qty, price in positions:
        db.add(DkbPosition(account_id=depot.id, isin=isin, ticker=ticker, name=ticker, quantity=Decimal(qty),
                           avg_buy_price=Decimal(price), current_price=Decimal(price),
                           current_value=Decimal(qty) * Decimal(price)))
    db.flush()
    return user


def test_last_years_payout_is_carried_forward_and_an_announced_one_wins():
    hist = [{"ex_date": "2025-12-20", "amount": 1.0}, {"ex_date": "2025-03-10", "amount": 0.9}]
    out = dc.upcoming_for(hist, TODAY)
    assert out == [(date(2026, 12, 20), 1.0, "expected")]  # March is outside the 120-day window
    announced = hist + [{"ex_date": "2026-12-22", "amount": 1.1}]
    assert dc.upcoming_for(announced, TODAY) == [(date(2026, 12, 22), 1.1, "announced")]


def test_calendar_multiplies_by_quantity_and_skips_funds_that_pay_nothing(monkeypatch):
    db = _memory_db()
    user = _user_with_depot(db, [("DE0007164600", "SAP.DE", "10", "230"), ("IE00B4L5Y983", "EUNL.DE", "100", "100")])
    dc.clear_cache()
    monkeypatch.setattr(dc.market, "dividend_history", lambda _db, ticker, start, **_k: (
        [{"ex_date": "2025-12-20", "amount": 2.0}] if ticker == "SAP.DE" else []))
    monkeypatch.setattr(dc, "eur_price", lambda _db, _symbol, price, on=None, **_: price)
    out = dc.dividend_calendar(db, user.id, today=TODAY)
    assert out["estimate"] is True and out["not_tax_advice"] is True
    assert [i["ticker"] for i in out["upcoming"]] == ["SAP.DE"]
    assert out["upcoming"][0]["amount_eur"] == 20.0 and out["upcoming_total_eur"] == 20.0
    assert out["next"]["status"] == "expected"


def test_calendar_adds_holdings_typed_in_by_hand_and_totals_the_year(monkeypatch):
    db = _memory_db()
    user = _user_with_depot(db, [("DE0007164600", "SAP.DE", "10", "230")])
    portfolio = Portfolio(user_id=user.id, name="Main", currency="EUR")
    db.add(portfolio)
    db.flush()
    db.add(Holding(portfolio_id=portfolio.id, name="SAP", ticker="SAP.DE", asset_type="stock", quantity=Decimal("5"),
                   currency="EUR", source="manual"))
    db.flush()
    dc.clear_cache()
    monkeypatch.setattr(dc.market, "dividend_history", lambda _db, ticker, start, **_k: [
        {"ex_date": "2025-12-20", "amount": 2.0}, {"ex_date": "2026-06-20", "amount": 1.0}])
    monkeypatch.setattr(dc, "eur_price", lambda _db, _symbol, price, on=None, **_: price)
    out = dc.dividend_calendar(db, user.id, today=TODAY)
    assert out["upcoming"][0]["quantity"] == 15.0
    assert out["upcoming_total_eur"] == 30.0  # inside 120 days
    assert out["next_12m_total_eur"] == 45.0  # both payouts of the year


def _trade(db, user, side="buy", days_ago=3, isin="DE0007164600"):
    row = ActivityLedgerEntry(user_id=user.id, source="manual", dedupe_hash=uuid4().hex, activity_type=side,
                              date=TODAY - timedelta(days=days_ago), amount=Decimal(100), description="SAP", isin=isin,
                              symbol="SAP.DE")
    db.add(row)
    db.flush()
    return row


def test_journal_asks_for_a_note_on_recent_trades_and_stores_one(monkeypatch):
    db = _memory_db()
    user = _user_with_depot(db, [("DE0007164600", "SAP.DE", "10", "230")])
    trade = _trade(db, user)
    monkeypatch.setattr(tj, "eur_closes", lambda *_a, **_k: {})
    assert tj.journal(db, user.id, today=TODAY)["pending"] == 1
    tj.set_note(db, user.id, trade.id, "  cheap vs peers   and a clean balance sheet ", 12)
    out = tj.journal(db, user.id, today=TODAY)
    assert out["pending"] == 0
    assert out["entries"][0]["why"] == "cheap vs peers and a clean balance sheet" and out["entries"][0]["running"] is True


def test_journal_scores_against_the_benchmark_and_flips_the_sign_for_a_sell(monkeypatch):
    db = _memory_db()
    user = _user_with_depot(db, [("DE0007164600", "SAP.DE", "10", "230")])
    buy, sell = _trade(db, user, "buy", 100), _trade(db, user, "sell", 100)
    start = (TODAY - timedelta(days=100)).isoformat()
    series = {"SAP.DE": {start: 100.0, TODAY.isoformat(): 120.0}, "EUNL.DE": {start: 100.0, TODAY.isoformat(): 110.0}}
    monkeypatch.setattr(tj, "eur_closes", lambda _db, symbol, **_k: series[symbol])
    monkeypatch.setattr(tj, "benchmark_ticker", lambda _db: "EUNL.DE")
    tj.set_note(db, user.id, buy.id, "momentum", 3)
    tj.set_note(db, user.id, sell.id, "trim", 3)
    rows = {r["side"]: r for r in tj.journal(db, user.id, today=TODAY)["entries"]}
    assert rows["buy"]["return_pct"] == 20.0 and rows["buy"]["benchmark_pct"] == 10.0 and rows["buy"]["excess_pct"] == 10.0
    assert rows["sell"]["excess_pct"] == -10.0 and rows["buy"]["running"] is False


def test_journal_refuses_an_empty_note_a_bad_horizon_and_someone_elses_trade():
    db = _memory_db()
    user = _user_with_depot(db, [])
    other = _user_with_depot(db, [])
    trade = _trade(db, user)
    with pytest.raises(ValueError):
        tj.set_note(db, user.id, trade.id, "   ", 12)
    with pytest.raises(ValueError):
        tj.set_note(db, user.id, trade.id, "why", 7)
    with pytest.raises(LookupError):
        tj.set_note(db, other.id, trade.id, "why", 12)


def test_position_share_finds_a_held_instrument_by_ticker_or_isin():
    db = _memory_db()
    user = _user_with_depot(db, [("DE0007164600", "SAP.DE", "10", "100"), ("IE00B4L5Y983", "EUNL.DE", "90", "100")])
    by_ticker = position_share(db, user.id, ticker="sap.de")
    assert by_ticker["held"] and by_ticker["value_eur"] == 1000.0 and by_ticker["share"] == 0.1
    assert position_share(db, user.id, isin="IE00B4L5Y983")["share"] == 0.9
    assert position_share(db, user.id, ticker="NOPE")["held"] is False


def test_journal_scores_one_shared_window_and_nothing_when_a_series_is_stale(monkeypatch):
    db = _memory_db()
    user = _user_with_depot(db, [("DE0007164600", "SAP.DE", "10", "230")])
    buy = _trade(db, user, "buy", 100)
    start, stop = (TODAY - timedelta(days=100)).isoformat(), (TODAY - timedelta(days=90)).isoformat()
    bench = {start: 100.0, stop: 101.0, TODAY.isoformat(): 130.0}
    monkeypatch.setattr(tj, "benchmark_ticker", lambda _db: "EUNL.DE")
    tj.set_note(db, user.id, buy.id, "momentum", 3)
    # instrument series stops 90 days ago: both legs are scored to that date, not the benchmark's last close
    series = {"SAP.DE": {start: 100.0, stop: 110.0}, "EUNL.DE": bench}
    monkeypatch.setattr(tj, "eur_closes", lambda _db, symbol, **_k: series[symbol])
    row = tj.journal(db, user.id, today=TODAY)["entries"][0]
    assert row["return_pct"] == 10.0 and row["benchmark_pct"] == 1.0
    # a single shared date leaves the row unscored
    series["SAP.DE"] = {start: 100.0}
    row = tj.journal(db, user.id, today=TODAY)["entries"][0]
    assert row["return_pct"] is None and row["excess_pct"] is None


def test_a_failed_provider_read_is_reported_not_cached_as_nothing(monkeypatch):
    db = _memory_db()
    user = _user_with_depot(db, [("DE0007164600", "SAP.DE", "10", "230")])
    dc.clear_cache()
    monkeypatch.setattr(dc, "eur_price", lambda _db, _symbol, price, on=None, **_: price)

    def boom(_db, _ticker, _start, **_k):
        raise RuntimeError("provider down")

    monkeypatch.setattr(dc.market, "dividend_history", boom)
    out = dc.dividend_calendar(db, user.id, today=TODAY)
    assert out["unreadable"] == ["SAP.DE"] and out["upcoming"] == []
    # the next request reads again and recovers: nothing was cached for the failure
    monkeypatch.setattr(dc.market, "dividend_history", lambda _db, _t, _s, **_k: [{"ex_date": "2025-12-20", "amount": 2.0}])
    out = dc.dividend_calendar(db, user.id, today=TODAY)
    assert out["unreadable"] == [] and out["upcoming_total_eur"] == 20.0


def test_monthly_chart_covers_a_year_and_splits_announced_from_expected(monkeypatch):
    db = _memory_db()
    user = _user_with_depot(db, [("DE0007164600", "SAP.DE", "10", "230")])
    dc.clear_cache()
    monkeypatch.setattr(dc, "eur_price", lambda _db, _symbol, price, on=None, **_: price)
    monkeypatch.setattr(dc.market, "dividend_history", lambda _db, _t, _s, **_k: [
        {"ex_date": "2026-07-10", "amount": 1.0}, {"ex_date": "2026-12-22", "amount": 2.0}])
    out = dc.dividend_calendar(db, user.id, today=TODAY)
    months = {m["month"]: m for m in out["monthly"]}
    assert months["2026-12"]["announced_eur"] == 20.0 and months["2027-07"]["expected_eur"] == 10.0
    assert [i["ex_date"][:7] for i in out["upcoming"]] == ["2026-12"]  # the list stays at 120 days


def test_a_provider_answering_not_ok_is_unreadable_not_a_payer_of_nothing(monkeypatch):
    """The production chain never raises: yfinance turns a timeout or throttle into ok=False."""
    db = _memory_db()
    user = _user_with_depot(db, [("DE0007164600", "SAP.DE", "10", "230")])
    dc.clear_cache()

    class Registry:
        def __init__(self, ok):
            self.ok = ok

        def get_dividends(self, _ticker, _start):
            return {"ok": self.ok, "data": [{"ex_date": "2025-12-20", "amount": 2.0}] if self.ok else []}

    monkeypatch.setattr(dc.market, "build_provider_registry", lambda _db: Registry(False))
    monkeypatch.setattr(dc, "eur_price", lambda _db, _symbol, price, on=None, **_: price)
    assert dc.dividend_calendar(db, user.id, today=TODAY)["unreadable"] == ["SAP.DE"]
    monkeypatch.setattr(dc.market, "build_provider_registry", lambda _db: Registry(True))
    out = dc.dividend_calendar(db, user.id, today=TODAY)
    assert out["unreadable"] == [] and out["upcoming_total_eur"] == 20.0
    # the plain reader keeps reading a failure as nothing, for its other callers
    monkeypatch.setattr(dc.market, "build_provider_registry", lambda _db: Registry(False))
    assert dc.market.dividend_history(db, "SAP.DE", TODAY) == []


def test_a_hand_entry_with_isin_only_takes_the_synced_listing(monkeypatch):
    db = _memory_db()
    user = _user_with_depot(db, [("DE0007164600", "SAP.DE", "10", "230")])
    portfolio = Portfolio(user_id=user.id, name="Main", currency="EUR")
    db.add(portfolio)
    db.flush()
    db.add(Holding(portfolio_id=portfolio.id, name="SAP", isin="DE0007164600", ticker=None, asset_type="stock",
                   quantity=Decimal("5"), currency="EUR", source="manual"))
    db.flush()
    monkeypatch.setattr(dc, "combined_positions", lambda *_a: [])  # the twin is waiting for review
    held = dc._held(db, user.id)
    assert [(h.ticker, h.quantity) for h in held] == [("SAP.DE", Decimal("5"))]


def test_histories_are_read_side_by_side_and_keep_each_position_apart(monkeypatch):
    """The reads overlap (a barrier that only opens when two are inside it) and no answer lands on another ticker."""
    db = _memory_db()
    user = _user_with_depot(db, [("DE0007164600", "SAP.DE", "10", "230"), ("US0378331005", "AAPL", "4", "190")])
    dc.clear_cache()
    barrier = threading.Barrier(2, timeout=5)

    def read(_db, ticker, _start, **_k):
        barrier.wait()
        return [{"ex_date": "2025-12-20", "amount": 2.0 if ticker == "SAP.DE" else 1.0}]

    monkeypatch.setattr(dc.market, "dividend_history", read)
    monkeypatch.setattr(dc, "eur_price", lambda _db, _symbol, price, on=None, **_: price)
    out = dc.dividend_calendar(db, user.id, today=TODAY)
    assert out["unreadable"] == []
    assert {i["ticker"]: i["amount_eur"] for i in out["upcoming"]} == {"SAP.DE": 20.0, "AAPL": 4.0}


def test_a_provider_that_does_not_answer_in_time_is_unreadable_and_not_waited_for(monkeypatch):
    db = _memory_db()
    user = _user_with_depot(db, [("DE0007164600", "SAP.DE", "10", "230")])
    dc.clear_cache()
    release = threading.Event()

    def stuck(_db, _ticker, _start, **_k):
        release.wait(5)
        return []

    monkeypatch.setattr(dc.market, "dividend_history", stuck)
    monkeypatch.setattr(dc, "READ_BUDGET_S", 0.05)
    try:
        assert dc.dividend_calendar(db, user.id, today=TODAY)["unreadable"] == ["SAP.DE"]
    finally:
        release.set()


def test_a_provider_setup_that_fails_leaves_the_payers_unreadable(monkeypatch):
    db = _memory_db()
    user = _user_with_depot(db, [("DE0007164600", "SAP.DE", "10", "230")])
    dc.clear_cache()

    def broken(_db):
        raise RuntimeError("secret unreadable")

    monkeypatch.setattr(dc.market, "build_provider_registry", broken)
    assert dc.dividend_calendar(db, user.id, today=TODAY)["unreadable"] == ["SAP.DE"]
