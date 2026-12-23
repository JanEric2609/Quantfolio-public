"""One person's own data as a ZIP of CSV files (roadmap L-P6).

Every table is read with a filter on that person, so a family member only ever gets their own rows. Internal keys, raw
provider payloads and dedupe hashes are left out; credentials, passkeys and sessions are not tables here at all.
For German accounts the files use ``;`` and a decimal comma, which is what Excel expects there.
"""
from __future__ import annotations

import csv
import io
import zipfile
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.foundation.live_positions import live_positions
from app.foundation.models.entities import (
    ActivityLedgerEntry,
    Category,
    ConnectedAccount,
    DkbAccount,
    DkbTransaction,
    EnvelopeBudget,
    Expense,
    Goal,
    Holding,
    IncomeSource,
    Invoice,
    Portfolio,
    PortfolioSnapshot,
    Subscription,
    TargetAllocation,
    TaxLedgerEvent,
    TaxLot,
    TaxResidencyPeriod,
    TradeJournalEntry,
    TransactionLog,
    WatchlistItem,
)

_HIDDEN = {"id", "external_id", "dedupe_hash", "dkb_dedupe_hash", "source_ref", "account_ref"}


def _columns(model: type) -> list[str]:
    return [
        c.key for c in inspect(model).column_attrs
        if c.key not in _HIDDEN and not c.key.endswith(("_id", "_json", "_hash"))
    ]


def _cell(value: Any, german: bool) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float, Decimal)):
        text = format(value, "f") if isinstance(value, Decimal) else repr(value)
        return text.replace(".", ",") if german else text
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    text = str(value)
    # A spreadsheet runs a cell starting with these as a formula.
    return "'" + text if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text


#: Synced bank and broker positions come from ``live_positions`` (the one reader of those tables).
_POSITION_COLUMNS = [
    "source", "isin", "ticker", "name", "quantity", "avg_buy_price", "current_price", "current_value", "currency", "last_synced",
]


def _csv(columns: list[str], rows: list[Any], german: bool, extra: dict[str, Any]) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out, delimiter=";" if german else ",")
    writer.writerow(columns + list(extra))
    writer.writerows(
        [[_cell(getattr(r, c), german) for c in columns] + [_cell(f(r), german) for f in extra.values()] for r in rows]
    )
    return out.getvalue().encode("utf-8-sig")


def _tables(db: Session, user_id: str) -> list[tuple[str, type, list[Any]]]:
    def own(model: Any) -> list[Any]:
        return db.query(model).filter(model.user_id == user_id).all()

    holdings = db.query(Holding).join(Portfolio, Holding.portfolio_id == Portfolio.id).filter(Portfolio.user_id == user_id)
    trades = (
        db.query(TransactionLog)
        .join(Holding, TransactionLog.holding_id == Holding.id)
        .join(Portfolio, Holding.portfolio_id == Portfolio.id)
        .filter(Portfolio.user_id == user_id)
    )

    def of_bank(model: Any) -> list[Any]:
        return db.query(model).join(DkbAccount, model.account_id == DkbAccount.id).filter(DkbAccount.user_id == user_id).all()

    return [
        ("holdings", Holding, holdings.all()),
        ("holding_trades", TransactionLog, trades.all()),
        ("watchlist", WatchlistItem, own(WatchlistItem)),
        ("target_mix", TargetAllocation, own(TargetAllocation)),
        ("goals", Goal, own(Goal)),
        ("value_history", PortfolioSnapshot, own(PortfolioSnapshot)),
        ("accounts", ConnectedAccount, own(ConnectedAccount)),
        ("activity", ActivityLedgerEntry, own(ActivityLedgerEntry)),
        ("trade_notes", TradeJournalEntry, own(TradeJournalEntry)),
        ("bank_accounts", DkbAccount, own(DkbAccount)),
        ("bank_transactions", DkbTransaction, of_bank(DkbTransaction)),
        ("spending_categories", Category, own(Category)),
        ("expenses", Expense, own(Expense)),
        ("subscriptions", Subscription, own(Subscription)),
        ("income", IncomeSource, own(IncomeSource)),
        ("invoices", Invoice, own(Invoice)),
        ("budgets", EnvelopeBudget, own(EnvelopeBudget)),
        ("tax_lots", TaxLot, own(TaxLot)),
        ("tax_events", TaxLedgerEvent, own(TaxLedgerEvent)),
        ("tax_residency", TaxResidencyPeriod, own(TaxResidencyPeriod)),
    ]


def _links(db: Session, user_id: str) -> dict[str, dict[str, Any]]:
    """Readable columns in place of internal ids: which holding, category, account or trade a row belongs to."""
    holdings = {
        h.id: h.name
        for h in db.query(Holding).join(Portfolio, Holding.portfolio_id == Portfolio.id).filter(Portfolio.user_id == user_id)
    }
    categories = {c.id: c.name for c in db.query(Category).filter(Category.user_id == user_id)}
    accounts = {a.id: a.iban for a in db.query(DkbAccount).filter(DkbAccount.user_id == user_id)}
    trades = {
        a.id: f"{a.date.isoformat()} {a.symbol or a.isin or a.description}"
        for a in db.query(ActivityLedgerEntry).filter(ActivityLedgerEntry.user_id == user_id)
    }
    category = {"category": lambda r: categories.get(r.category_id)}
    account = {"account": lambda r: accounts.get(r.account_id)}
    return {
        "holding_trades": {"holding": lambda r: holdings.get(r.holding_id)},
        "expenses": category,
        "subscriptions": category,
        "budgets": category,
        "bank_transactions": {**account, **category},
        "trade_notes": {"trade": lambda r: trades.get(r.activity_id)},
    }


def export_zip(db: Session, user_id: str, *, language: str = "en") -> bytes:
    """A ZIP with one CSV per kind of data the person has (empty kinds are left out)."""
    german = language == "de"
    buffer = io.BytesIO()
    links = _links(db, user_id)
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, model, rows in _tables(db, user_id):
            if rows:
                archive.writestr(f"{name}.csv", _csv(_columns(model), rows, german, links.get(name, {})))
        positions = live_positions(db, user_id, include_unreconciled=True)
        if positions:
            archive.writestr("synced_positions.csv", _csv(_POSITION_COLUMNS, positions, german, {}))
        archive.writestr(
            "README.txt",
            "Ihre Daten aus Quantfolio. Eine Datei je Datenart; Zugangsdaten sind nicht enthalten.\n"
            if german
            else "Your data from Quantfolio. One file per kind of data; sign-in details are not included.\n",
        )
    return buffer.getvalue()
