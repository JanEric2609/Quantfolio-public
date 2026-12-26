"""Two identical bookings are two bookings, umlauts survive, and a typed-in holding DKB reports too counts once."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.foundation.budget import account_name_for_expense
from app.foundation.core.db import Base
from app.foundation.dividend_calendar import _held
from app.foundation.dkb.adapter import _number_repeats
from app.foundation.dkb.service import dkb_sync_service
from app.foundation.live_positions import kept_beside_manual
from app.foundation.models.entities import (
    ActivityLedgerEntry,
    BrokerPosition,
    ConnectedAccount,
    DkbPosition,
    DkbTransaction,
    Expense,
    Holding,
    PortfolioSnapshot,
    User,
)
from app.foundation.portfolio_service import main_portfolio, snapshot_book_positions, wealth_summary

ISIN = "IE00B4L5Y983"


def _memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


def _user(db, role="family"):
    user = User(username="mum", password_hash="x", role=role)
    db.add(user)
    db.commit()
    return user.id


def _snapshot(rows):
    return {
        "accounts": [{"iban": "DE1", "type": "giro", "balance": Decimal("100")},
                     {"iban": "DE2", "type": "depot", "balance": Decimal("0")}],
        "transactions": _number_repeats(rows),
        "positions": [{"iban": "DE2", "isin": ISIN, "name": "Münchener Fonds", "quantity": 4,
                       "current_price": 100, "current_value": 400}],
    }


def _coffee():
    return {"iban": "DE1", "date": date.today(), "amount": Decimal("-3.50"), "currency": "EUR",
            "reference": "Bäckerei Müller Straße"}


def test_identical_bookings_are_both_kept_with_their_umlauts_and_a_repeat_sync_adds_nothing():
    db = _memory_db()
    user_id = _user(db)
    for _ in range(2):
        dkb_sync_service.persist_snapshot(db, user_id, _snapshot([_coffee(), _coffee()]))
        db.commit()
    assert [e.description for e in db.query(Expense)] == ["Bäckerei Müller Straße"] * 2
    assert db.query(DkbTransaction).count() == 2


def test_long_bank_text_fits_the_servers_columns_which_count_bytes():
    """The server's database is SQL_ASCII: varchar(250) holds 250 bytes, and one umlaut takes two. SQLite checks
    neither, so the stored lengths are."""
    db = _memory_db()
    user_id = _user(db)
    snapshot = _snapshot([{**_coffee(), "reference": "Überweisung für " + "ü" * 300}])
    snapshot["positions"][0]["name"] = "ü" * 200
    dkb_sync_service.persist_snapshot(db, user_id, snapshot)
    db.commit()
    for text, limit in ((db.query(Expense).one().description, 250),
                        (db.query(ActivityLedgerEntry).one().description, 300),
                        (db.query(DkbPosition).one().name, 200)):
        assert limit - 1 <= len(text.encode("utf-8")) <= limit and text.endswith("ü")
    assert db.query(DkbTransaction).one().reference.endswith("ü" * 300)  # unlimited column: the full text


def test_the_same_statement_read_twice_is_not_doubled():
    db = _memory_db()
    user_id = _user(db)
    snapshot = _snapshot([_coffee()])
    snapshot["transactions"] += _number_repeats([_coffee()])
    dkb_sync_service.persist_snapshot(db, user_id, snapshot)
    db.commit()
    assert db.query(Expense).count() == 1


def test_a_typed_holding_dkb_reports_too_is_listed_but_counted_once():
    db = _memory_db()
    user_id = _user(db)
    db.add(Holding(portfolio_id=main_portfolio(db, user_id).id, name="typed", isin=ISIN, ticker="EUNL.DE", quantity=4,
                   avg_buy_price=Decimal("90"), asset_type="etf"))
    db.commit()
    dkb_sync_service.persist_snapshot(db, user_id, _snapshot([]))
    db.commit()
    wealth = wealth_summary(db, user_id)
    assert wealth["total_value"] == 500
    assert wealth["security_value"] == 400 and wealth["manual_value"] == 0
    assert [p["name"] for p in wealth["uncounted_positions"]] == ["typed"]
    assert [p["source"] for p in wealth["positions"]] == ["dkb"]
    # DKB names no type; without the typed one the split on the overview read "Other 100 %".
    assert wealth["positions"][0]["asset_type"] == "etf"
    snapshot_book_positions(db, user_id)
    assert db.query(PortfolioSnapshot).one().total_value == 500
    # The dividends page forecasts the payouts of the same shares, not of twice as many.
    # The bank row's symbol is looked up online and may be missing; then the typed one stands in.
    for listing in (None, "EUNL.DE"):
        db.query(DkbPosition).one().ticker = listing
        db.commit()
        assert [(h.ticker, h.quantity) for h in _held(db, user_id)] == [("EUNL.DE", 4)]


def test_the_owner_still_counts_a_holding_typed_in_beside_dkb():
    db = _memory_db()
    user_id = _user(db, role="admin")
    db.add(Holding(portfolio_id=main_portfolio(db, user_id).id, name="elsewhere", isin=ISIN, quantity=4,
                   avg_buy_price=Decimal("90"), asset_type="etf"))
    db.commit()
    dkb_sync_service.persist_snapshot(db, user_id, _snapshot([]))
    db.commit()
    wealth = wealth_summary(db, user_id)
    assert wealth["total_value"] == 860 and wealth["uncounted_positions"] == []


def test_keep_both_needs_every_broker_depot_to_say_so():
    db = _memory_db()
    user_id = _user(db)
    for source, raw in (("scalable", '{"reconcile": {"%s": "keep_both"}}' % ISIN), ("trading212", "{}")):
        account = ConnectedAccount(user_id=user_id, source=source, external_id=source, name=source,
                                   institution=source, account_type="depot", raw_json=raw)
        db.add(account)
        db.flush()
        db.add(BrokerPosition(user_id=user_id, connected_account_id=account.id, source=source, isin=ISIN,
                              name="x", quantity=1, currency="EUR", current_value=100))
        db.commit()
        assert kept_beside_manual(db, user_id) == ({ISIN} if source == "scalable" else set())


def test_the_same_booking_on_two_accounts_is_two_expenses():
    db = _memory_db()
    user_id = _user(db)
    second = {**_coffee(), "iban": "DE2"}
    # A later sync reads both again, and in the other order.
    for rows in ([_coffee(), second], [second, _coffee()]):
        snapshot = _snapshot([])
        snapshot["transactions"] = [row for one in rows for row in _number_repeats([one])]
        dkb_sync_service.persist_snapshot(db, user_id, snapshot)
        db.commit()
    assert db.query(Expense).count() == 2
    assert db.query(DkbTransaction).count() == 2
    assert {account_name_for_expense(db, e) for e in db.query(Expense)} == {"Giro *DE1", "Depot *DE2"}


def test_a_booking_that_shows_up_on_the_second_account_a_day_later_is_added():
    db = _memory_db()
    user_id = _user(db)
    for row in (_coffee(), {**_coffee(), "iban": "DE2"}):
        dkb_sync_service.persist_snapshot(db, user_id, _snapshot([row]))
        db.commit()
    assert db.query(Expense).count() == 2
