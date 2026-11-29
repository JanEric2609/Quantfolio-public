"""Signal bus (book-core P1): every producer records ``(strategy, instrument, direction, conviction ...)`` here."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.foundation.models.entities import Signal

DIRECTIONS = ("long", "short", "flat")


def emit(db: Session, *, strategy_id: str, instrument_key: str, direction: str, conviction: Decimal | float = 0,
         horizon_days: int | None = None, stop_price: Decimal | None = None, target_price: Decimal | None = None,
         evidence_ref: str | None = None, ts: datetime | None = None) -> Signal:
    """Record one signal. Idempotent on ``evidence_ref`` (the existing row is returned). Flushes, no commit."""
    if direction not in DIRECTIONS:
        raise ValueError(f"direction must be one of {DIRECTIONS}")
    conv = Decimal(str(conviction))
    if not Decimal(0) <= conv <= Decimal(1):
        raise ValueError("conviction must be between 0 and 1")
    if evidence_ref:
        existing = db.scalar(select(Signal).where(Signal.evidence_ref == evidence_ref))
        if existing is not None:
            return existing
    row = Signal(strategy_id=strategy_id, instrument_key=instrument_key, direction=direction, conviction=conv,
                 horizon_days=horizon_days, stop_price=stop_price, target_price=target_price,
                 evidence_ref=evidence_ref)
    if ts is not None:
        row.ts = ts
    try:
        with db.begin_nested():
            db.add(row)
    except IntegrityError:
        # another producer won the race on evidence_ref: converge on its row
        winner = db.scalar(select(Signal).where(Signal.evidence_ref == evidence_ref)) if evidence_ref else None
        if winner is None:
            raise
        return winner
    return row


def recent(db: Session, *, strategy_id: str | None = None, instrument_key: str | None = None,
           limit: int = 100) -> list[Signal]:
    q = select(Signal).order_by(Signal.ts.desc()).limit(limit)
    if strategy_id:
        q = q.where(Signal.strategy_id == strategy_id)
    if instrument_key:
        q = q.where(Signal.instrument_key == instrument_key)
    return list(db.scalars(q))
