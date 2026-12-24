"""The owner's whole book of securities: synced positions plus the holdings typed in by hand, one line per instrument.

:func:`app.foundation.live_positions.combined_positions` knows only what a bank or broker reports. A view of the book's
risk that stops there reads "nothing to show" for someone who enters their holdings by hand, and too little for a mixed
book, while net worth and dividends count both. A holding typed in that a bank or broker reports too is taken for the
same shares and counted once, at the reported figure, unless the owner said to keep both. (Net worth still adds a
typed-in twin of a DKB position; the member page asks to remove it.)
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal

from sqlalchemy.orm import Session

from app.foundation.asset_class import wrapper_from_name
from app.foundation.asset_lookup import find_asset
from app.foundation.live_positions import (
    CombinedPosition,
    asset_type_for,
    combined_positions,
    kept_beside_manual,
    manual_holdings_filter,
)
from app.foundation.models.entities import Holding, Portfolio
from app.foundation.portfolio_utils import holding_market_value

#: Instrument types that are themselves spread over many issuers.
FUND_KINDS = frozenset({"etf", "fund", "bond_etf", "money_market"})


@dataclass(frozen=True)
class BookLine(CombinedPosition):
    """One instrument in the whole book. ``kind`` is what it is where anything says so (the broker, the owner, our
    instrument list or its name), else ``None``: DKB reports no type."""

    kind: str | None = None
    by_hand: Decimal = Decimal("0")  # the euro value of the part typed in by hand

    @property
    def is_fund(self) -> bool:
        return self.kind in FUND_KINDS


def _kind(db: Session, isin: str | None, ticker: str | None, name: str | None, stated: str | None) -> str | None:
    if stated and stated != "other":
        return stated
    asset = find_asset(db, isin=isin, symbol=ticker, symbol_fallback=False) if isin else None
    if asset is not None and asset.asset_type and asset.asset_type != "other":
        return asset.asset_type
    return wrapper_from_name(name)


def whole_book(db: Session, user_id: str) -> list[BookLine]:
    """Every security of *user_id* worth something, in euros at market."""
    lines: dict[str, BookLine] = {}
    for p in combined_positions(db, user_id, include_unreconciled=True):
        if p.value > 0:
            lines[p.key] = BookLine(
                **{name: getattr(p, name) for name in CombinedPosition.__dataclass_fields__},
                kind=_kind(db, p.isin, p.ticker, p.name, asset_type_for(p.security_type)),
            )
    typed_in = (
        db.query(Holding)
        .join(Portfolio, Holding.portfolio_id == Portfolio.id)
        .filter(Portfolio.user_id == user_id, manual_holdings_filter())
        .all()
    )
    if not typed_in:
        return list(lines.values())
    reported = {name: line for line in lines.values() for name in (line.isin, (line.ticker or "").upper()) if name}
    keep_both = kept_beside_manual(db, user_id)
    for h in typed_in:
        value, quantity = Decimal(str(holding_market_value(db, h))), Decimal(h.quantity or 0)
        isin = (h.isin or "").upper()
        twin = reported.get(isin or (h.ticker or "").upper())
        ticker = h.ticker or (twin.ticker if twin else None)
        key = twin.key if twin else isin or (ticker or "").upper()
        if value <= 0 or quantity <= 0 or not key or (twin and twin.isin not in keep_both):
            continue
        same = lines.get(key)
        if same is not None:
            lines[key] = replace(same, quantity=same.quantity + quantity, value=same.value + value,
                                 ticker=same.ticker or ticker, by_hand=same.by_hand + value)
            continue
        kind = _kind(db, isin or None, ticker, h.name, (h.asset_type or "").strip().lower() or None)
        lines[key] = BookLine(
            isin=isin, ticker=ticker, name=h.name or ticker or isin, quantity=quantity, value=value,
            avg_buy_price=h.avg_buy_price, current_price=None, security_type=(kind or "").upper() or None, depots=(),
            kind=kind, by_hand=value,
        )
    return list(lines.values())
