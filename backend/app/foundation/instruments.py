"""Instrument namespace for the book core (P1): the id signals and books point at, with its symbol on each venue.

It is not a second security master: ``securities`` / ``security_listings`` stay canonical for identity. An instrument
with an ISIN is the same thing as that security (the ISIN is unique here too); one without (an index such as
``sym:SPX``) has no security row. ``proxy_for`` links an ETF stand-in to the index it replaces."""
from __future__ import annotations

import json
import weakref

import sqlalchemy as sa
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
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
    if row is None and isin:  # the ISIN is unique: an instrument that already has it is the one to refresh
        row = db.scalar(select(Instrument).where(Instrument.isin == isin))
    if row is None:
        row = Instrument(key=key, symbols_json="{}", asset_class=asset_class or "unknown")
        try:
            with db.begin_nested():
                db.add(row)
                db.flush()  # inside the savepoint, so a lost race is caught here and not later
        except IntegrityError:
            row = db.scalar(select(Instrument).where(Instrument.key == key))
            if row is None:
                raise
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


_TABLE_READY: weakref.WeakKeyDictionary[Engine, bool] = weakref.WeakKeyDictionary()


def _table_ready(db: Session) -> bool:
    """True once the ``instruments`` table exists on this session's database (remembered per engine).

    Checked with the inspector rather than by trying the query, so a database that is not migrated yet
    costs a metadata call, not a failed statement inside the caller's transaction.
    """
    bind = db.get_bind()
    engine = bind if isinstance(bind, Engine) else bind.engine
    if _TABLE_READY.get(engine):
        return True
    # On the session's own connection: a second connection to the same database would, on a shared
    # single-connection pool, roll back what the caller has flushed but not committed.
    ready = sa.inspect(db.connection()).has_table(Instrument.__tablename__)
    if ready:
        _TABLE_READY[engine] = True
    return ready


def find(db: Session, *, isin: str | None = None, symbol: str | None = None) -> Instrument | None:
    """The instrument for an ISIN (checked first) or else for a symbol-only ``sym:`` key; None when absent.

    Also None when the table is not there yet (a database not migrated to the revision that creates it). A
    read: it never flushes the caller's pending changes.
    """
    if not _table_ready(db):
        return None
    with db.no_autoflush:
        if isin:
            row = db.scalar(select(Instrument).where(Instrument.isin == isin.strip().upper()))
            if row is not None:
                return row
        if symbol:
            return db.scalar(select(Instrument).where(Instrument.key == key_for(symbol=symbol)))
    return None


def venue_symbols(row: Instrument | None) -> dict[str, str]:
    """The venue -> symbol map of an instrument; empty for None or for a damaged ``symbols_json``."""
    if row is None:
        return {}
    try:
        data = json.loads(row.symbols_json or "{}")
    except ValueError:
        return {}
    return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}


def symbol_on(row: Instrument, venue: str) -> str | None:
    return json.loads(row.symbols_json or "{}").get(venue)


def stand_ins_for(db: Session, index_key: str) -> list[Instrument]:
    """ETFs registered as stand-ins for an index (``proxy_for``), in key order."""
    return list(db.scalars(select(Instrument).where(Instrument.proxy_for == index_key).order_by(Instrument.key)))


def backfill_from_registry(db: Session) -> int:
    """Create or refresh one instrument per ISIN in the ``assets`` registry (and one per symbol-only asset).

    Read-only on everything but ``instruments``: the name, currency, the Yahoo symbol and, when Trading 212
    lists the ISIN, its ticker are copied from what the registry and the broker list already say, using the
    same asset pick (``find_asset``) every other reader uses. Idempotent: a second run changes nothing.

    Careful about what is already there: an instrument that already carries the ISIN under another key is
    refreshed under that key (the ISIN is unique); a symbol-only asset whose symbol also sits on an asset with
    an ISIN is not given a second instrument; an existing row keeps its ``asset_class``, name and currency (blanks are filled; a new row gets the
    registry's type, ``unknown`` when it has none). Flushes, no commit; returns the number of instruments touched.
    """
    from app.foundation.asset_lookup import find_asset
    from app.foundation.broker_instruments import Trading212Listings
    from app.foundation.models.entities import Asset

    t212 = Trading212Listings(db)
    rows = db.query(Asset.isin, Asset.symbol).order_by(Asset.isin, Asset.symbol, Asset.id).all()
    symbols_with_isin = {(sym or "").upper() for isin, sym in rows if (isin or "").strip() and sym}
    touched = 0
    seen: set[str] = set()
    for raw_isin, symbol in rows:
        isin = (raw_isin or "").strip().upper() or None
        if isin is None and (not symbol or symbol.upper() in symbols_with_isin):
            continue
        key = key_for(isin=isin, symbol=symbol)
        if isin is not None:
            holder = db.scalar(select(Instrument).where(Instrument.isin == isin))
            if holder is not None:
                key = holder.key
        if key in seen:
            continue
        seen.add(key)
        asset = find_asset(db, isin=raw_isin if isin else None, symbol=symbol if not isin else None,
                           symbol_fallback=not isin)
        if asset is None:
            continue
        existing = db.scalar(select(Instrument).where(Instrument.key == key))
        symbols: dict[str, str] = {}
        if asset.symbol:
            symbols["yahoo"] = asset.symbol
        lines = t212.lines(isin)
        if lines:
            symbols["t212"] = lines[0][0]
        name = (asset.name or "")[:120] or None
        currency = (asset.currency or None) and asset.currency[:3]
        if existing is not None:  # only fill what is blank; never overwrite what is already there
            name = None if existing.name else name
            currency = None if existing.currency else currency
        upsert(db, key, isin=isin if existing is None or existing.isin == isin else None, name=name,
               asset_class=None if existing is not None else ((asset.asset_type or "unknown")[:16]),
               currency=currency, symbols=symbols or None)
        touched += 1
    return touched
