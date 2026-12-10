from datetime import date
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.foundation.core.db import Base
from app.foundation.models.entities import DkbAccount, DkbPosition, IndexUniverseMember, User
from app.foundation.xray import UNCLASSIFIED, book_xray, index_sector_weights

MSCI_WORLD = "IE00B4L5Y983"  # mapped to the msci_world index in etf_currency


def _memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


def _user(db):
    user = User(id=str(uuid4()), username=f"u_{uuid4().hex[:8]}", password_hash="x")
    db.add(user)
    db.flush()
    return user


def _depot(db, user, positions):
    depot = DkbAccount(user_id=user.id, type="depot", balance=Decimal("0"))
    db.add(depot)
    db.flush()
    for isin, ticker, value in positions:
        db.add(DkbPosition(account_id=depot.id, isin=isin, ticker=ticker, name=ticker, quantity=Decimal("1"),
                           avg_buy_price=Decimal(value), current_price=Decimal(value), current_value=Decimal(value)))
    db.flush()


def _members(db):
    for isin, sector, w in (("US0000000001", "Information Technology", 0.6), ("DE0000000002", "Financials", 0.4)):
        db.add(IndexUniverseMember(index_key="msci_world", isin=isin, name=isin, country=isin[:2], currency="USD",
                                   sector=sector, weight=w, as_of=date(2026, 12, 1)))
    db.flush()


def test_index_sector_weights_sum_to_one():
    db = _memory_db()
    _members(db)
    w = index_sector_weights(db, "msci_world")
    assert w is not None and abs(sum(w.values()) - 1) < 1e-9 and round(w["Financials"], 2) == 0.4
    assert index_sector_weights(db, "dax") is None


def test_fund_on_msci_world_is_opened_up_and_unmapped_part_is_named():
    db = _memory_db()
    _members(db)
    user = _user(db)
    _depot(db, user, [(MSCI_WORLD, "EUNL.DE", "9000"), ("US9999999999", "ZZZ", "1000")])
    out = book_xray(db, user.id)
    assert out["available"] and out["estimate"] is True and out["not_tax_advice"] is True
    sectors = {r["name"]: r["weight"] for r in out["sector_view"]["rows"]}
    assert round(sectors["Information Technology"], 2) == 0.54 and round(sectors["Financials"], 2) == 0.36
    assert round(sectors[UNCLASSIFIED], 2) == 0.10  # the direct stock has no sector on file
    assert round(out["sector_view"]["covered"], 2) == 0.90
    currencies = {r["name"]: r["weight"] for r in out["currency_view"]["rows"]}
    assert "USD" in currencies and abs(sum(currencies.values()) - 1) < 0.01


def test_empty_book_is_unavailable():
    db = _memory_db()
    user = _user(db)
    out = book_xray(db, user.id)
    assert out["available"] is False and out["sector_view"] is None


def test_unmapped_fund_and_warrant_are_not_read_as_stocks():
    from app.foundation.models.entities import Asset

    db = _memory_db()
    _members(db)
    user = _user(db)
    db.add(Asset(isin="IE00AAAAAAA1", symbol="THEM", name="Thematic ETF", asset_type="etf", country="IE", sector="Tech"))
    db.add(Asset(isin="DE000WARRANT", symbol="WAR", name="Warrant", asset_type="derivative", country="DE", sector="Tech"))
    _depot(db, user, [("IE00AAAAAAA1", "THEM", "500"), ("DE000WARRANT", "WAR", "500")])
    out = book_xray(db, user.id)
    assert out["country_view"]["covered"] == 0
    assert out["sector_view"]["covered"] == 0
    assert out["country_view"]["rows"] == [{"name": UNCLASSIFIED, "weight": 1.0}]
