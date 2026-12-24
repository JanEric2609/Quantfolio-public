"""The risk views read the whole book: synced positions and the holdings typed in by hand."""
from __future__ import annotations

import json
from datetime import UTC, date, datetime
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

import pytest
from conftest import _memory_db

from app.foundation.concentration_stress import book_concentration, concentration_from
from app.foundation.models.entities import (
    Asset,
    BrokerPosition,
    ConnectedAccount,
    DkbAccount,
    DkbPosition,
    Holding,
    Portfolio,
    PriceCache,
    User,
)
from app.foundation.position_share import position_share
from app.foundation.scenario_stress import book_stress
from app.foundation.whole_book import whole_book
from app.foundation.xray import UNCLASSIFIED, book_xray

WORLD, SHARE, BONDS = "IE00B4L5Y983", "DE0007164600", "IE00BDBRDM35"


def _user(db) -> tuple[User, Portfolio]:
    user = User(id=uuid4().hex, username=f"u_{uuid4().hex[:8]}", password_hash="x")
    db.add(user)
    db.flush()
    portfolio = Portfolio(user_id=user.id, name="Main", currency="EUR")
    db.add(portfolio)
    db.flush()
    return user, portfolio


def _typed_in(db, portfolio, isin, ticker, qty, cost, asset_type="etf", close=None, source="manual") -> None:
    db.add(Holding(portfolio_id=portfolio.id, isin=isin, ticker=ticker, name=ticker or isin, quantity=Decimal(qty),
                   avg_buy_price=Decimal(cost), currency="EUR", asset_type=asset_type, source=source))
    if close is not None:
        db.add(PriceCache(ticker=ticker, date=date.today(), close=Decimal(close), currency="EUR", source="test",
                          fetched_at=datetime.now(UTC)))
    db.commit()


def _dkb(db, user, isin, ticker, name, value) -> None:
    depot = DkbAccount(user_id=user.id, type="depot", balance=Decimal("0"))
    db.add(depot)
    db.flush()
    db.add(DkbPosition(account_id=depot.id, isin=isin, ticker=ticker, name=name, quantity=Decimal("1"),
                       avg_buy_price=Decimal(value), current_price=Decimal(value), current_value=Decimal(value)))
    db.commit()


def test_a_book_typed_in_by_hand_has_an_xray_and_a_stress_table():
    db = _memory_db()
    user, portfolio = _user(db)
    _typed_in(db, portfolio, WORLD, "EUNL.DE", "10", "80", close="100")
    xray = book_xray(db, user.id)
    assert xray["available"] and xray["securities_value"] == 1000 and xray["by_hand_value"] == 1000
    assert xray["estimate"] is True and xray["not_tax_advice"] is True
    stress = book_stress(db, user.id)
    assert stress["available"] and stress["value_eur"] == 1000 and stress["reverse"] is None
    assert stress["concentration"]["largest_is_fund"] is True
    assert position_share(db, user.id, isin=WORLD)["share"] == 1.0


def test_synced_and_typed_in_holdings_add_up_and_mirrored_copies_do_not_count_again():
    db = _memory_db()
    user, portfolio = _user(db)
    _dkb(db, user, WORLD, "EUNL.DE", "ISHSIII-CORE MSCI WLD DLA", "600")
    _typed_in(db, portfolio, WORLD, "EUNL.DE", "6", "90", source="dkb_sync")  # the mirror of the depot above
    _typed_in(db, portfolio, SHARE, "SAP.DE", "2", "150", asset_type="stock", close="200")
    book = {p.isin: p for p in whole_book(db, user.id)}
    assert {k: float(p.value) for k, p in book.items()} == {WORLD: 600.0, SHARE: 400.0}
    assert book[SHARE].kind == "stock" and float(book[SHARE].by_hand) == 400 and float(book[WORLD].by_hand) == 0
    assert book_xray(db, user.id)["securities_value"] == 1000


def test_a_broker_position_with_an_unreviewed_twin_counts_once():
    db = _memory_db()
    user, portfolio = _user(db)
    account = ConnectedAccount(user_id=user.id, source="scalable", external_id="d1", account_type="depot", name="Depot",
                               currency="EUR", balance=Decimal("0"))
    db.add(account)
    db.flush()
    db.add(BrokerPosition(user_id=user.id, connected_account_id=account.id, source="scalable", isin=WORLD, ticker="EUNL.DE",
                          name="iShares Core MSCI World", quantity=Decimal("10"), current_price=Decimal("100"),
                          current_value=Decimal("1000"), currency="EUR", security_type="ETF"))
    _typed_in(db, portfolio, WORLD, None, "10", "100")  # typed in with its ISIN only
    (line,) = whole_book(db, user.id)
    assert float(line.quantity) == 10 and float(line.value) == pytest.approx(1000)
    assert line.ticker == "EUNL.DE" and line.is_fund


def _at_scalable(db, user, isin, ticker, value, decision=None) -> None:
    raw = json.dumps({"reconcile": {isin: decision}}) if decision else None
    account = ConnectedAccount(user_id=user.id, source="scalable", external_id="d1", account_type="depot", name="Depot",
                               currency="EUR", balance=Decimal("0"), raw_json=raw)
    db.add(account)
    db.flush()
    db.add(BrokerPosition(user_id=user.id, connected_account_id=account.id, source="scalable", isin=isin, ticker=ticker,
                          name="Fund", quantity=Decimal("10"), current_price=Decimal(value) / 10,
                          current_value=Decimal(value), currency="EUR", security_type="ETF"))
    db.commit()


def test_a_dkb_position_that_was_also_typed_in_counts_once_at_the_banks_figure():
    db = _memory_db()
    user, portfolio = _user(db)
    _dkb(db, user, WORLD, "EUNL.DE", "ISHSIII-CORE MSCI WLD DLA", "600")
    _typed_in(db, portfolio, WORLD, "EUNL.DE", "6", "90", close="100")
    (line,) = whole_book(db, user.id)
    assert float(line.value) == 600 and line.by_hand == 0
    assert book_xray(db, user.id)["securities_value"] == 600


def test_a_twin_typed_in_by_ticker_or_without_a_value_does_not_change_the_synced_position():
    db = _memory_db()
    user, portfolio = _user(db)
    _at_scalable(db, user, WORLD, "EUNL.DE", "1000")
    _typed_in(db, portfolio, None, "EUNL.DE", "10", "90", close="100")
    (line,) = whole_book(db, user.id)
    assert float(line.value) == 1000
    other, other_portfolio = _user(db)
    _at_scalable(db, other, WORLD, "EUNL.DE", "1000")
    _typed_in(db, other_portfolio, WORLD, None, "0", "0")
    (line,) = whole_book(db, other.id)
    assert float(line.value) == 1000


def test_two_real_positions_the_owner_said_to_keep_both_of_add_up():
    db = _memory_db()
    user, portfolio = _user(db)
    _at_scalable(db, user, WORLD, "EUNL.DE", "1000", decision="keep_both")
    _typed_in(db, portfolio, WORLD, "EUNL.DE", "5", "90", close="100")
    (line,) = whole_book(db, user.id)
    assert float(line.value) == 1500 and float(line.by_hand) == 500 and float(line.quantity) == 15


def test_a_bond_fund_is_a_fund_in_the_xray_too():
    db = _memory_db()
    user, _ = _user(db)
    db.add(Asset(symbol="EUNA.DE", isin=BONDS, name="Global Bonds", asset_type="bond_etf", currency="EUR", country="Ireland"))
    _dkb(db, user, BONDS, "EUNA.DE", "GLOBAL BONDS", "900")
    assert [r["name"] for r in book_xray(db, user.id)["country_view"]["rows"]] == [UNCLASSIFIED]


def test_a_year_of_saving_is_not_read_off_the_record_when_part_of_the_book_is_typed_in():
    record = {"available": True, "value_start_eur": 100.0, "net_contributions_eur": 1200.0, "days": 365}
    for typed_in, saving in ((False, 1200.0), (True, None)):
        db = _memory_db()
        user, portfolio = _user(db)
        _dkb(db, user, WORLD, "EUNL.DE", "ISHSIII-CORE MSCI WLD DLA", "6000")
        if typed_in:
            _typed_in(db, portfolio, SHARE, "SAP.DE", "2", "150", asset_type="stock", close="200")
        with patch("app.foundation.book_performance.compute_book_performance", return_value=record):
            assert book_stress(db, user.id)["saving_per_year_eur"] == saving


def test_a_fund_at_dkb_is_a_fund_although_the_bank_names_no_type():
    db = _memory_db()
    user, _ = _user(db)
    db.add(Asset(symbol="EUNL.DE", isin=WORLD, name="iShares Core MSCI World", asset_type="etf", currency="EUR"))
    _dkb(db, user, WORLD, "EUNL.DE", "ISHSIII-CORE MSCI WLD DLA", "900")
    view = book_concentration(db, user.id, book_xray(db, user.id))
    assert view["largest_is_fund"] is True and view["shocks"][0]["is_fund"] is True


def test_what_is_not_classified_is_never_the_largest_country_or_sector():
    view = {"rows": [{"name": UNCLASSIFIED, "weight": 0.7}, {"name": "Other", "weight": 0.2}, {"name": "DE", "weight": 0.1}]}
    only_unknown = {"rows": [{"name": UNCLASSIFIED, "weight": 1.0}]}
    out = concentration_from([("A", False, 100.0)], 100.0, view, only_unknown)
    assert [(s["kind"], s["name"]) for s in out["shocks"]] == [("holding", "A"), ("country", "DE")]


def test_another_members_holdings_stay_out():
    db = _memory_db()
    mine, my_portfolio = _user(db)
    other, _ = _user(db)
    _typed_in(db, my_portfolio, WORLD, "EUNL.DE", "10", "80", close="100")
    assert whole_book(db, other.id) == [] and book_xray(db, other.id)["available"] is False
    assert len(whole_book(db, mine.id)) == 1
