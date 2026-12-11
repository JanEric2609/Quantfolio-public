"""One door for EUR conversion rates: the value, where it came from and how old it is (roadmap C2).

``rate(db, ccy, on, purpose)`` answers with an :class:`FxQuote`. The ECB reference rate is the first choice (the
fixing of *on*, or the last one up to ``MAX_CARRY_DAYS`` earlier). Only a ``valuation`` or ``display`` read may fall
back to the market rate from stored FX bars; a ``tax`` read never does, because tax conversions use the ECB fixing
(see ``ecb_fx``). ``age_days`` is how many days the rate lags *on*, so a caller can say "rate from Friday".
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from sqlalchemy.orm import Session

from app.foundation import ecb_fx

Purpose = Literal["tax", "valuation", "display"]


@dataclass(frozen=True)
class FxQuote:
    value: float | None  # EUR per one unit of the currency
    source: str  # identity | ecb | market | none
    age_days: int | None  # days between *on* and the day the rate belongs to
    as_of: date | None

    @property
    def ok(self) -> bool:
        return self.value is not None


def rate(db: Session, ccy: str, on: date, purpose: Purpose = "valuation") -> FxQuote:
    ccy = (ccy or "").upper()
    if ccy == "EUR":
        return FxQuote(1.0, "identity", 0, on)
    for back in range(ecb_fx.MAX_CARRY_DAYS + 1):
        day = on - timedelta(days=back)
        value = ecb_fx.ecb_eur_per_unit_exact(ccy, day)
        if value:
            return FxQuote(value, "ecb", back, day)
    if purpose == "tax":
        return FxQuote(None, "none", None, None)
    from app.foundation.eur_prices import MAX_FX_CARRY_DAYS, eur_per_unit_by_date

    rates = eur_per_unit_by_date(db, ccy, days=max(40, (date.today() - on).days + 40)) or {}
    for back in range(MAX_FX_CARRY_DAYS + 1):
        day = on - timedelta(days=back)
        value = rates.get(day.isoformat())
        if value:
            return FxQuote(value, "market", back, day)
    return FxQuote(None, "none", None, None)
