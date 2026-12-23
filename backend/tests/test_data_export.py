"""The data download: only the caller's rows, no secrets or internal keys, spreadsheet-safe."""
from __future__ import annotations

import io
import zipfile
from datetime import date
from decimal import Decimal

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.foundation.core.db import Base
from app.foundation.data_export import export_zip
from app.foundation.family import is_allowed
from app.foundation.models.entities import (
    ActivityLedgerEntry,
    Category,
    DkbAccount,
    DkbPosition,
    DkbTransaction,
    Expense,
    Holding,
    Portfolio,
    TradeJournalEntry,
    TransactionLog,
    User,
    WatchlistItem,
)


def _memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


def _person(db, name: str, holding: str) -> User:
    user = User(username=name, password_hash="x", role="family")
    db.add(user)
    db.flush()
    portfolio = Portfolio(user_id=user.id, name="Main", currency="EUR")
    db.add(portfolio)
    db.flush()
    h = Holding(portfolio_id=portfolio.id, name=holding, asset_type="etf", quantity=Decimal("2.5"), currency="EUR", source="manual")
    db.add(h)
    db.flush()
    db.add(TransactionLog(holding_id=h.id, type="buy", date=date(2026, 1, 2), quantity=Decimal("2.5"), price=Decimal("10"), fees=Decimal("1")))
    db.add(WatchlistItem(user_id=user.id, name=f"watch {holding}", notes="=HYPERLINK(\"x\")"))
    account = DkbAccount(user_id=user.id, type="giro", iban=f"DE00{name}", balance=Decimal("5"), currency="EUR")
    category = Category(user_id=user.id, name="Food", color="#000", icon="x", type="expense")
    db.add_all([account, category])
    db.flush()
    db.add(DkbPosition(account_id=account.id, isin="IE00B4L5Y983", name=f"synced {holding}", quantity=Decimal("1"),
                       current_value=Decimal("80")))
    db.add(DkbTransaction(account_id=account.id, date=date(2026, 1, 3), amount=Decimal("-3.5"), currency="EUR",
                          reference=f"ref {holding}", category_id=category.id, source="fints", dedupe_hash=f"h{name}"))
    db.add(Expense(user_id=user.id, date=date(2026, 1, 3), amount=Decimal("3.5"), currency="EUR", description="bread",
                   category_id=category.id, source="manual"))
    entry = ActivityLedgerEntry(user_id=user.id, source="manual", dedupe_hash=f"a{name}", activity_type="buy",
                                date=date(2026, 1, 2), amount=Decimal("25"), currency="EUR", description="buy", symbol="EUNL.DE")
    db.add(entry)
    db.flush()
    db.add(TradeJournalEntry(user_id=user.id, activity_id=entry.id, why="long run", horizon_months=60))
    db.commit()
    return user


def _files(blob: bytes) -> dict[str, str]:
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        return {n: archive.read(n).decode("utf-8-sig") for n in archive.namelist()}


def test_only_own_rows_and_no_internal_columns():
    db = _memory_db()
    mum = _person(db, "mum", "MumFund")
    _person(db, "dad", "DadFund")
    files = _files(export_zip(db, mum.id))
    everything = "\n".join(files.values())
    assert "MumFund" in everything and "DadFund" not in everything and "DE00dad" not in everything
    header = "\n".join(text.splitlines()[0] for n, text in files.items() if n.endswith(".csv"))
    for hidden in ("user_id", "portfolio_id", "dedupe_hash", "raw_json", "password", "secret"):
        assert hidden not in header
    assert "MumFund" in files["holding_trades.csv"]
    assert "Food" in files["expenses.csv"] and "DE00mum" in files["bank_transactions.csv"]
    assert "EUNL.DE" in files["trade_notes.csv"]
    assert "synced MumFund" in files["synced_positions.csv"]
    assert "invoices.csv" not in files  # nothing of that kind
    assert "'=HYPERLINK" in files["watchlist.csv"]


def test_german_accounts_get_semicolons_and_decimal_commas():
    db = _memory_db()
    mum = _person(db, "mum", "MumFund")
    files = _files(export_zip(db, mum.id, language="de"))
    row = files["holdings.csv"].splitlines()[1]
    assert ";" in row and "2,5" in row
    assert "Ihre Daten" in files["README.txt"]


def test_family_accounts_may_download_their_data():
    assert is_allowed("GET", "/api/me/export")
    assert not is_allowed("POST", "/api/me/export")
