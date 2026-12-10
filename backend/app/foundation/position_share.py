"""How much of the real book one instrument is, for the "in your book" chip on its asset page."""
from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.foundation.live_positions import combined_positions


def position_share(db: Session, user_id: str, *, ticker: str | None = None, isin: str | None = None) -> dict[str, Any]:
    """``held`` with its EUR value and share of the securities, or ``held: False`` when the book does not hold it."""
    positions = [p for p in combined_positions(db, user_id, include_unreconciled=True) if p.value > 0]
    total = sum((p.value for p in positions), Decimal(0))
    t, i = (ticker or "").strip().upper(), (isin or "").strip().upper()
    for p in positions:
        if (i and p.isin and p.isin.upper() == i) or (t and p.ticker and p.ticker.upper() == t):
            return {
                "held": True, "name": p.name, "value_eur": round(float(p.value), 2),
                "share": round(float(p.value / total), 4) if total > 0 else 0.0,
                "quantity": float(p.quantity), "currency": "EUR",
            }
    return {"held": False, "name": None, "value_eur": 0.0, "share": 0.0, "quantity": 0.0, "currency": "EUR"}
