"""Paper books across a stock split, and a past day's snapshot taken after later trades."""
from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

import pytest
from conftest import _memory_db as full_db
from sqlalchemy import text

from app.decision.paper_portfolio import (
    credit_dividends,
    execute_trade,
    get_holdings,
    paper_quote_eur,
    snapshot_paper_portfolio,
)
from app.decision.paper_splits import apply_splits, apply_splits_everywhere
from app.foundation.models.entities import (
    ListingCurrency,
    PaperCashFlow,
    PaperHolding,
    PaperPortfolio,
    PaperSnapshot,
    PaperTrade,
    User,
)

TODAY = datetime.now(UTC).date()
QUOTE = "app.decision.paper_portfolio.market_quote"


def _at(day: date, hour: int = 10) -> datetime:
    return datetime(day.year, day.month, day.day, hour, tzinfo=UTC)


def _book(db, *, cash: str = "1000", started: date | None = None) -> PaperPortfolio:
    user = User(id=uuid4().hex, username=f"u_{uuid4().hex[:8]}", password_hash="x")
    db.add(user)
    db.commit()
    p = PaperPortfolio(user_id=user.id, name="P", initial_cash=Decimal(cash), baseline_value=Decimal(cash),
                       mandate="manual", managed_by="manual", inception_at=_at(started or TODAY - timedelta(days=30)))
    db.add(p)
    db.commit()
    return p


def _hold(db, p, ticker: str, qty: str, price: str, opened: date) -> PaperHolding:
    h = PaperHolding(portfolio_id=p.id, ticker=ticker, name=ticker, quantity=Decimal(qty), avg_buy_price=Decimal(price),
                     created_at=_at(opened))
    db.add(h)
    db.commit()
    return h


def _bars(db, ticker: str, closes: dict[date, float]) -> None:
    if db.query(ListingCurrency).filter(ListingCurrency.symbol == ticker).first() is None:
        db.add(ListingCurrency(symbol=ticker, currency="EUR", source="test"))
    db.execute(text("DELETE FROM bar_prices WHERE symbol = :s"), {"s": ticker})
    for d, close in closes.items():
        db.execute(text("INSERT INTO bar_prices (symbol, ts, open, high, low, close, volume, provider) "
                        "VALUES (:s, :ts, :c, :c, :c, :c, 1, 'yfinance')"),
                   {"s": ticker, "ts": datetime(d.year, d.month, d.day, tzinfo=UTC), "c": close})
    db.commit()


def _trade(db, p, ticker: str, side: str, qty: str, price: str, when: datetime, **kw) -> None:
    db.add(PaperTrade(portfolio_id=p.id, ticker=ticker, side=side, quantity=Decimal(qty), price=Decimal(price),
                      value=Decimal(qty) * Decimal(price), date=when, **kw))
    db.commit()


def _splits(events: dict[date, float]):
    return lambda symbol: {datetime(d.year, d.month, d.day): f for d, f in events.items()}


# --- a past day's snapshot -----------------------------------------------------------------------------------------


def test_yesterdays_snapshot_holds_yesterdays_positions_and_cash_not_todays_trades():
    db = full_db()
    yesterday = TODAY - timedelta(days=1)
    p = _book(db, cash="1000")
    _hold(db, p, "KEEP.DE", "10", "20", TODAY - timedelta(days=20))
    _hold(db, p, "SOLD.DE", "5", "40", TODAY - timedelta(days=20))
    for ticker, close in (("KEEP.DE", 21.0), ("SOLD.DE", 50.0), ("NEW.DE", 10.0)):
        _bars(db, ticker, {yesterday: close})
    with patch("app.decision.paper_portfolio.credit_dividends", return_value=[]):
        before = snapshot_paper_portfolio(db, p.id, as_of=yesterday)
        assert before["total_value"] == pytest.approx(1000 + 210 + 250)
        # This morning: sold out of one, topped up another, opened a third, at prices that moved overnight.
        with patch(QUOTE, side_effect=lambda _db, t: {"price": 1.0, "currency": "EUR"}):
            execute_trade(db, p.id, "SOLD.DE", "sell", 5, 60.0, fee=0.99, spread_bps=0)
            execute_trade(db, p.id, "KEEP.DE", "buy", 5, 24.0, fee=0.99, spread_bps=0)
            execute_trade(db, p.id, "NEW.DE", "buy", 30, 11.0, fee=0.99, spread_bps=0)
        db.add(PaperCashFlow(portfolio_id=p.id, date=TODAY, kind="dividend", ticker="KEEP.DE", quantity=Decimal("10"),
                             amount_per_unit=Decimal("1"), currency="EUR", amount_eur=Decimal("10")))
        db.commit()
        after = snapshot_paper_portfolio(db, p.id, as_of=yesterday)
        rows = {h["ticker"]: h for h in get_holdings(db, p.id, as_of=yesterday)}
    assert after == before
    assert set(rows) == {"KEEP.DE", "SOLD.DE"}
    assert rows["SOLD.DE"]["quantity"] == 5 and rows["SOLD.DE"]["avg_buy_price"] == pytest.approx(40)
    assert rows["KEEP.DE"]["quantity"] == 10 and rows["KEEP.DE"]["avg_buy_price"] == pytest.approx(20)
    # The book itself is untouched by looking back.
    assert {h.ticker: float(h.quantity) for h in db.query(PaperHolding)} == {"KEEP.DE": 15.0, "NEW.DE": 30.0}


def test_a_book_started_today_gets_no_row_for_yesterday(monkeypatch):
    from app import worker

    db = full_db()
    old, new = _book(db), _book(db, started=TODAY)
    monkeypatch.setattr("app.foundation.core.db.SessionLocal", lambda: db)
    monkeypatch.setattr(db, "close", lambda: None)
    with patch("app.decision.paper_portfolio.credit_dividends", return_value=[]):
        assert worker.refresh_yesterdays_paper_snapshots() == {"refreshed": 1, "failed": 0}
    assert [s.portfolio_id for s in db.query(PaperSnapshot)] == [old.id] != [new.id]


# --- splits --------------------------------------------------------------------------------------------------------


def test_a_split_changes_the_shares_and_the_cost_per_share_but_not_the_value():
    db = full_db()
    opened, ex = TODAY - timedelta(days=20), TODAY - timedelta(days=2)
    p = _book(db, cash="0")
    _hold(db, p, "SPLT", "10", "100", opened)
    # Re-pulled after the split: every stored close is per new share.
    _bars(db, "SPLT", {opened: 10.1, TODAY - timedelta(days=1): 11.0})
    out = apply_splits(db, p.id, fetch=_splits({ex: 10.0}))
    assert out == [{"ticker": "SPLT", "ex_date": ex.isoformat(), "factor": 10.0}]
    h = db.query(PaperHolding).one()
    assert float(h.quantity) == 100 and float(h.avg_buy_price) == pytest.approx(10)
    with patch(QUOTE, return_value={"price": 11.0, "currency": "EUR"}):
        row = get_holdings(db, p.id)[0]
    assert row["market_value"] == pytest.approx(1100) and row["return_pct"] == pytest.approx(0.1)
    assert apply_splits(db, p.id, fetch=_splits({ex: 10.0})) == []  # once only
    assert float(db.query(PaperHolding).one().quantity) == 100


def test_a_split_waits_until_the_stored_prices_show_it():
    db = full_db()
    opened, ex = TODAY - timedelta(days=20), TODAY - timedelta(days=1)
    p = _book(db, cash="0")
    _hold(db, p, "SPLT", "10", "100", opened)
    _bars(db, "SPLT", {opened: 101.0, TODAY - timedelta(days=2): 110.0})  # still per old share
    assert apply_splits(db, p.id, fetch=_splits({ex: 10.0})) == []
    assert float(db.query(PaperHolding).one().quantity) == 10
    # Meanwhile the live quote is per new share: valued at the last close, and too old to trade at.
    with patch(QUOTE, return_value={"price": 11.0, "currency": "EUR"}):
        quote = paper_quote_eur(db, "SPLT")
        assert quote["price"] == pytest.approx(110) and quote["stale"] is True
        assert get_holdings(db, p.id)[0]["market_value"] == pytest.approx(1100)


def test_an_ordinary_move_is_not_taken_for_a_split():
    db = full_db()
    _bars(db, "MOVE", {TODAY - timedelta(days=1): 100.0})
    with patch(QUOTE, return_value={"price": 72.0, "currency": "EUR"}):
        assert paper_quote_eur(db, "MOVE")["price"] == pytest.approx(72)


def test_splits_before_the_position_was_opened_and_reverse_splits():
    db = full_db()
    opened = TODAY - timedelta(days=20)
    p = _book(db, cash="0")
    _hold(db, p, "REV", "100", "2", opened)
    _bars(db, "REV", {opened: 20.0})
    out = apply_splits(db, p.id, fetch=_splits({opened - timedelta(days=5): 4.0, TODAY: 0.1, TODAY + timedelta(days=3): 2.0}))
    assert [e["factor"] for e in out] == [0.1]
    h = db.query(PaperHolding).one()
    assert float(h.quantity) == 10 and float(h.avg_buy_price) == pytest.approx(20)


def test_a_second_split_is_measured_from_a_buy_the_first_one_already_restated():
    db = full_db()
    bought, first, second = (TODAY - timedelta(days=n) for n in (20, 10, 1))
    p = _book(db, cash="0")
    _hold(db, p, "TWO", "5", "120", bought)
    _trade(db, p, "TWO", "buy", "5", "120", _at(bought))
    _bars(db, "TWO", {bought: 60.0})
    assert len(apply_splits(db, p.id, fetch=_splits({first: 2.0}))) == 1
    events = _splits({first: 2.0, second: 3.0})
    assert apply_splits(db, p.id, fetch=events) == []  # the series still counts only the first
    _bars(db, "TWO", {bought: 20.0})
    assert [e["factor"] for e in apply_splits(db, p.id, fetch=events)] == [3.0]
    assert float(db.query(PaperHolding).one().quantity) == 30


def test_dividends_and_a_past_snapshot_count_older_trades_in_todays_shares():
    db = full_db()
    opened, ex_div, sold, ex_split = (TODAY - timedelta(days=n) for n in (20, 10, 6, 2))
    p = _book(db, cash="0")
    _hold(db, p, "SPLT", "6", "100", opened)
    _trade(db, p, "SPLT", "sell", "4", "110", _at(sold), avg_cost=Decimal("100"))
    _bars(db, "SPLT", {opened: 10.0, sold - timedelta(days=1): 11.0, TODAY - timedelta(days=1): 11.0})
    assert apply_splits(db, p.id, fetch=_splits({ex_split: 10.0}))
    rows = [{"ex_date": ex_div.isoformat(), "amount": 0.1}]  # restated per new share
    with patch("app.foundation.market.dividend_history", return_value=rows), \
         patch("app.foundation.withholding_tax.withholding_rate", return_value=0.0):
        booked = credit_dividends(db, p.id)
    assert booked[0]["quantity"] == pytest.approx(100) and booked[0]["amount_eur"] == pytest.approx(10)
    held = get_holdings(db, p.id, as_of=sold - timedelta(days=1))
    assert held[0]["quantity"] == pytest.approx(100) and held[0]["market_value"] == pytest.approx(1100)


def test_shares_bought_at_the_new_price_before_the_split_was_booked_are_not_multiplied():
    db = full_db()
    opened, ex = TODAY - timedelta(days=20), TODAY - timedelta(days=1)
    p = _book(db, cash="0")
    # Seeded with 10 old shares at 100 (no buy trade), then 20 new ones at 11 after the series was re-pulled.
    _hold(db, p, "SPLT", "30", "40.666667", opened)
    _trade(db, p, "SPLT", "buy", "20", "11", _at(TODAY, 0))
    _bars(db, "SPLT", {opened: 10.0, ex: 11.0})
    assert apply_splits(db, p.id, fetch=_splits({ex: 10.0}))
    h = db.query(PaperHolding).one()
    assert float(h.quantity) == 120  # 10 x 10 + 20
    assert float(h.quantity * h.avg_buy_price) == pytest.approx(1220, abs=0.01)  # what it cost has not changed
    before = get_holdings(db, p.id, as_of=TODAY - timedelta(days=1))
    assert before[0]["quantity"] == pytest.approx(100) and before[0]["avg_buy_price"] == pytest.approx(10, abs=0.001)


def test_shares_bought_at_the_old_price_on_the_ex_date_are_multiplied():
    db = full_db()
    opened, ex = TODAY - timedelta(days=20), TODAY - timedelta(days=1)
    p = _book(db, cash="0")
    _hold(db, p, "SPLT", "15", "100", opened)
    _trade(db, p, "SPLT", "buy", "5", "109", _at(ex, 9))  # before the open, at the evening's close
    _bars(db, "SPLT", {opened: 10.0, ex: 11.0})
    assert apply_splits(db, p.id, fetch=_splits({ex: 10.0}))
    assert float(db.query(PaperHolding).one().quantity) == 150
    trade = db.query(PaperTrade).one()  # restated, so that a rebuilt day before it is right as well
    assert float(trade.quantity) == 50 and float(trade.price) == pytest.approx(10.9) and float(trade.value) == 545
    assert get_holdings(db, p.id, as_of=ex - timedelta(days=1))[0]["quantity"] == pytest.approx(100)


def test_shares_sold_at_the_new_price_before_the_split_was_booked_are_new_shares():
    db = full_db()
    opened, ex = TODAY - timedelta(days=20), TODAY - timedelta(days=1)
    p = _book(db, cash="0")
    _hold(db, p, "SPLT", "6", "100", opened)  # 10 held, 4 sold after the re-pull
    _trade(db, p, "SPLT", "sell", "4", "11", _at(TODAY, 0), avg_cost=Decimal("100"))
    _bars(db, "SPLT", {opened: 10.0, ex: 11.0})
    assert apply_splits(db, p.id, fetch=_splits({ex: 10.0}))
    assert float(db.query(PaperHolding).one().quantity) == 96


def test_a_seeded_holding_goes_through_two_splits():
    db = full_db()
    opened, first, second = (TODAY - timedelta(days=n) for n in (20, 10, 1))
    p = _book(db, cash="0")
    _hold(db, p, "TWO", "10", "120", opened)
    _bars(db, "TWO", {opened: 60.0})
    assert apply_splits(db, p.id, fetch=_splits({first: 2.0}))
    _bars(db, "TWO", {opened: 20.0})
    assert [e["factor"] for e in apply_splits(db, p.id, fetch=_splits({first: 2.0, second: 3.0}))] == [3.0]
    h = db.query(PaperHolding).one()
    assert float(h.quantity) == 60 and float(h.avg_buy_price) == pytest.approx(20)


def test_the_split_guard_finds_the_bars_of_a_us_suffixed_ticker():
    db = full_db()
    _bars(db, "SPLT", {TODAY - timedelta(days=1): 110.0})
    with patch(QUOTE, return_value={"price": 11.0, "currency": "EUR"}):
        assert paper_quote_eur(db, "SPLT.US")["stale"] is True


def test_every_book_is_checked_and_each_symbol_asked_for_once():
    db = full_db()
    opened = TODAY - timedelta(days=20)
    for _ in range(2):
        _hold(db, _book(db, cash="0"), "SPLT", "1", "100", opened)
    _bars(db, "SPLT", {opened: 50.0})
    asked: list[str] = []

    def fetch(symbol: str):
        asked.append(symbol)
        return {datetime(TODAY.year, TODAY.month, TODAY.day): 2.0}

    out = apply_splits_everywhere(db, fetch=fetch)
    assert asked == ["SPLT"] and len(out["applied"]) == 2
    assert [float(h.quantity) for h in db.query(PaperHolding)] == [2.0, 2.0]
    assert apply_splits_everywhere(db, fetch=lambda s: None)["applied"] == []  # an unreadable lookup changes nothing
