"""C3: a paper fill pays half the spread (roadmap 2026-12-11)."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from conftest import _memory_db

from app.decision.paper_portfolio import execute_trade
from app.decision.paper_portfolio import fill_spread_bps as _real_fill_spread_bps  # before conftest's stub
from app.foundation.models.entities import PaperPortfolio, PaperTrade, User


def _portfolio(db, cash="1000"):
    user = User(username="spread", password_hash="x")
    db.add(user)
    db.commit()
    p = PaperPortfolio(user_id=user.id, name="S", initial_cash=Decimal(cash), baseline_value=Decimal(cash),
                       inception_at=datetime.now(UTC) - timedelta(days=30))
    db.add(p)
    db.commit()
    return p


def test_a_buy_fills_above_the_quote_and_a_sell_below_it_and_the_trade_records_it():
    db = _memory_db()
    p = _portfolio(db)
    buy = execute_trade(db, p.id, "AAA", "buy", 2, 100.0, spread_bps=10.0)
    assert buy["price"] == 100.1 and buy["value"] == 200.2
    sell = execute_trade(db, p.id, "AAA", "sell", 1, 100.0, spread_bps=10.0)
    assert sell["price"] == 99.9
    row = db.get(PaperTrade, sell["id"])
    assert float(row.spread_bps or 0) == 10.0
    # a fill at the quote records no spread
    flat = execute_trade(db, p.id, "BBB", "buy", 1, 50.0, spread_bps=0)
    assert flat["price"] == 50.0 and db.get(PaperTrade, flat["id"]).spread_bps is None


def test_a_buy_the_cash_covers_only_without_the_spread_is_shrunk_to_what_it_pays_for():
    db = _memory_db()
    p = _portfolio(db, cash="1000")
    booked = execute_trade(db, p.id, "AAA", "buy", 10, 100.0, spread_bps=10.0)  # 10 units at the quote cost exactly 1000
    assert booked["quantity"] < 10 and abs(booked["value"] - 1000.0) < 0.01


def test_a_buy_that_cash_cannot_cover_even_at_the_quote_is_still_refused():
    import pytest

    db = _memory_db()
    p = _portfolio(db, cash="500")
    with pytest.raises(ValueError, match="Insufficient cash"):
        execute_trade(db, p.id, "AAA", "buy", 10, 100.0, spread_bps=10.0)


def test_the_spread_table_is_the_shared_one_and_the_setting_can_turn_it_off(monkeypatch):
    db = _memory_db()
    monkeypatch.setattr("app.decision.paper_portfolio.resolve_paper_asset_type", lambda _db, _t, isin=None: "etf")
    assert _real_fill_spread_bps(db, "EUNL.DE") == 5.0
    monkeypatch.setattr("app.decision.paper_portfolio.resolve_paper_asset_type", lambda _db, _t, isin=None: "stock")
    assert _real_fill_spread_bps(db, "SAP.DE") == 10.0
    from app.foundation.settings import upsert_public_settings

    upsert_public_settings(db, {"paper_fill_spread_enabled": False})
    assert _real_fill_spread_bps(db, "SAP.DE") == 0.0
