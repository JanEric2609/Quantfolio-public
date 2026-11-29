"""Instrument master (book-core P1): one id per tradable thing, with its symbol on each venue."""
from __future__ import annotations

import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.foundation.models.entities import Instrument


def key_for(*, isin: str | None = None, symbol: str | None = None) -> str:
    """``isin:<ISIN>`` when an ISIN is known, else ``sym:<SYMBOL>``."""
    if isin:
        return f"isin:{isin.strip().upper()}"
    if symbol:
        return f"sym:{symbol.strip().upper()}"
    raise ValueError("an ISIN or a symbol is required")


def upsert(db: Session, key: str, *, isin: str | None = None, name: str | None = None,
           asset_class: str | None = None, currency: str | None = None,
           symbols: dict[str, str] | None = None, proxy_for: str | None = None) -> Instrument:
    """Create or update by key. Symbols merge per venue; other fields only overwrite when given. Flushes, no commit."""
    row = db.scalar(select(Instrument).where(Instrument.key == key))
    if row is None:
        row = Instrument(key=key, symbols_json="{}", asset_class=asset_class or "etf")
        db.add(row)
    for attr, value in (("isin", isin), ("name", name), ("asset_class", asset_class),
                        ("currency", currency), ("proxy_for", proxy_for)):
        if value:
            setattr(row, attr, value)
    if symbols:
        merged = json.loads(row.symbols_json or "{}")
        merged.update(symbols)
        row.symbols_json = json.dumps(merged, sort_keys=True)
    db.flush()
    return row


def symbol_on(row: Instrument, venue: str) -> str | None:
    return json.loads(row.symbols_json or "{}").get(venue)


def stand_ins_for(db: Session, index_key: str) -> list[Instrument]:
    """ETFs registered as stand-ins for an index (``proxy_for``), in key order."""
    return list(db.scalars(select(Instrument).where(Instrument.proxy_for == index_key).order_by(Instrument.key)))
