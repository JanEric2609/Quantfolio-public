"""What a leveraged position has to earn before it pays anything (roadmap L-R6). Display only.

The break-even is a move of the underlying your way: the round-trip costs (spread and fees) divided by the leverage,
plus the financing of the borrowed part for each night held. A knock-out's strike is moved by the issuer every night
by a reference rate plus a margin; the margin is not quoted, so it is assumed and labelled. A warrant also loses time
value, which needs its terms and is not included.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy.orm import Session

from app.foundation.estr import stored_fixings

#: Assumed issuer margin over the reference rate on a knock-out's borrowed part, a year.
ISSUER_MARGIN = 0.03
#: Reference rate used when no €STR fixing is stored.
FALLBACK_RATE = 0.02


def financing_rate(db: Session) -> float:
    """The stored €STR (a fraction) plus the assumed issuer margin."""
    fixings = stored_fixings(db)
    base = fixings[-1][1] if fixings else None
    return (FALLBACK_RATE if base is None else base / 100.0) + ISSUER_MARGIN


def nights(start: datetime, end: datetime | None) -> int:
    return 0 if end is None else max(0, (end.date() - start.date()).days)


def product_line(
    db: Session, product_type: str, leverage: Decimal | float | None, spread_pct: Decimal | float | None,
    fees_eur: Decimal | float, notional_eur: Decimal | float, held_nights: int,
) -> str | None:
    """The break-even and financing line of a knock-out or warrant proposal; None without leverage or notional."""
    lev, notional = float(leverage or 0), float(notional_eur or 0)
    if lev <= 0 or notional <= 0:
        return None
    once = (float(spread_pct or 0) + float(fees_eur) / notional) / lev
    if product_type != "knockout":
        return f"Break-even: a {once:.2%} move your way covers spread and fees; time decay comes on top."
    rate = financing_rate(db)
    a_night = max(0.0, lev - 1.0) / lev * rate / 365.0
    return (f"Break-even: a {once + a_night * held_nights:.2%} move your way over {held_nights} night(s). "
            f"Financing about {max(0.0, lev - 1.0) * rate:.0%} a year of the premium (margin assumed).")


def cfd_line(spread_bp: Decimal | float, overnight_rate: Decimal | float, held_nights: int) -> str:
    """The same for a CFD: the spread once, the overnight fee on the whole position each night."""
    move = float(spread_bp) / 10_000.0 + float(overnight_rate) * held_nights
    return (f"Break-even: a {move:.2%} move your way over {held_nights} night(s); "
            f"holding it a year would cost {float(overnight_rate) * 365:.0%} of the position.")
