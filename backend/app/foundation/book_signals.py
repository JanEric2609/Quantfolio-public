"""Dual-write for the book core (P1): record what a producer just did as an instrument and a signal.

Producers call these after their own write. They never raise and never touch the producer's transaction:
each runs in a savepoint and a database error is logged and swallowed, so the old tables stay the source of truth.
"""
from __future__ import annotations

import logging
import re
from decimal import Decimal

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.foundation import instruments, signals

logger = logging.getLogger(__name__)
_ISIN = re.compile(r"[A-Z]{2}[A-Z0-9]{9}[0-9]")


def instrument_key(isin: str | None, ticker: str | None) -> str | None:
    if isin and _ISIN.fullmatch(isin.strip().upper()):
        return instruments.key_for(isin=isin)
    if ticker and ticker.strip():
        return instruments.key_for(symbol=ticker)
    return None


def record(db: Session, *, strategy_id: str, isin: str | None, ticker: str | None, direction: str,
           name: str | None = None, symbols: dict[str, str] | None = None, currency: str | None = None, asset_class: str | None = None,
           stop_price: Decimal | None = None, target_price: Decimal | None = None,
           evidence_ref: str | None = None, conviction: Decimal | float = 0) -> bool:
    """One instrument upsert and one signal. ``conviction`` 0 means unrated. True when a signal row exists."""
    key = instrument_key(isin, ticker)
    if key is None:
        return False
    try:
        with db.begin_nested():
            instruments.upsert(db, key, isin=isin if key.startswith("isin:") else None, name=(name or "")[:120] or None,
                               currency=currency, asset_class=asset_class,
                               symbols=symbols)
            signals.emit(db, strategy_id=strategy_id[:48], instrument_key=key, direction=direction,
                         conviction=conviction, stop_price=stop_price, target_price=target_price,
                         evidence_ref=evidence_ref)
        return True
    except (SQLAlchemyError, ValueError) as exc:
        logger.warning("book signal not recorded for %s: %s", strategy_id, type(exc).__name__)
        return False
