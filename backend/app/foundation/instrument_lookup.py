"""One answer to "what is this ticker?": the facts lookup (roadmap C1, first step of the instrument master).

The facts about a tradable thing are spread over several tables: the ``assets``
registry (ISIN, name, type), the Discover candidates (a name when the registry
has none), ``listing_currencies`` (the unit the symbol's prices are quoted in)
and Trading 212's list (its tickers and currencies per ISIN). This module is
the one read side over them, so callers stop re-implementing the lookup order.

Read-only and additive: no table, no write, no network. A caller that needs a
fact it does not carry asks the owning module, as before. ``resolve_instrument_name``
is the first consumer; its answers are unchanged.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.foundation import instruments
from app.foundation.asset_lookup import find_asset
from app.foundation.broker_instruments import Trading212Listings
from app.foundation.data_backbone.listing_currency import resolve_quote_currency
from app.foundation.instrument_taxonomy import (
    InstrumentType,
    classify_instrument,
    resolve_holding_asset_type,
)
from app.foundation.models.entities import DiscoverCandidate, ListingCurrency


@dataclass(frozen=True)
class InstrumentFacts:
    """What the app knows about one ticker; ``name`` always has a value."""

    ticker: str
    name: str
    isin: str | None = None
    # The raw registry value, found by ISIN or else by symbol. For the type of a holding being
    # created use ``holding_asset_type``, which matches by ISIN only.
    asset_type: str | None = None
    instrument_type: InstrumentType = "equity"
    exchange: str | None = None
    base_currency: str | None = None
    quote_currency: str | None = None
    trading212: tuple[tuple[str, str | None], ...] = field(default_factory=tuple)
    in_registry: bool = False
    # From the ``instruments`` table, once it has been filled; empty before. Only added, never used to
    # change another field. ``venue_symbols`` belongs to the instrument (its Yahoo symbol is the one the
    # registry picked for the ISIN), not necessarily to the ticker that was asked about.
    instrument_key: str | None = None
    venue_symbols: dict[str, str] = field(default_factory=dict)

    @property
    def trading212_currency(self) -> str | None:
        """The currency a Trading 212 order would trade in (EUR lines come first), or None."""
        return self.trading212[0][1] if self.trading212 else None


def _candidate_name(db: Session, ticker: str) -> str | None:
    row = (
        db.query(DiscoverCandidate.name)
        .filter(DiscoverCandidate.symbol == ticker, DiscoverCandidate.name.isnot(None))
        .order_by(DiscoverCandidate.id.desc())
        .first()
    )
    return row[0] if row and row[0] else None


def lookup(db: Session, ticker: str, isin: str | None = None) -> InstrumentFacts:
    """The instrument behind *ticker* (and *isin* when known).

    Name order: the ``Asset`` registry, then the latest Discover candidate, then
    the ticker itself, the same order paper orders always used.
    """
    ticker_u = ticker.upper()
    asset = find_asset(db, isin=isin, symbol=ticker_u)
    name = asset.name if asset is not None and asset.name else None
    if name is None:
        name = _candidate_name(db, ticker_u) or ticker_u
    resolved_isin = (asset.isin if asset is not None and asset.isin else None) or isin
    quote = db.get(ListingCurrency, ticker_u)
    lines = tuple(Trading212Listings(db).lines(resolved_isin))
    master = instruments.find(db, isin=resolved_isin, symbol=ticker_u)
    return InstrumentFacts(
        ticker=ticker_u,
        name=name,
        isin=resolved_isin,
        asset_type=asset.asset_type if asset is not None else None,
        instrument_type=classify_instrument(ticker_u, name=name),
        exchange=asset.exchange if asset is not None else None,
        base_currency=asset.currency if asset is not None else None,
        quote_currency=quote.currency if quote is not None else None,
        trading212=lines,
        in_registry=asset is not None,
        instrument_key=master.key if master is not None else None,
        venue_symbols=instruments.venue_symbols(master),
    )


def holding_asset_type(
    db: Session,
    *,
    isin: str | None = None,
    symbol: str | None = None,
    name: str | None = None,
    source: str | None = None,
) -> str:
    """The ``asset_type`` a new holding gets (T3.1, DEC-E): an ISIN match in the registry is
    authoritative, otherwise the name/source/symbol heuristics decide. Owned by
    ``instrument_taxonomy.resolve_holding_asset_type``; this is its door on the master.
    """
    return resolve_holding_asset_type(db, isin=isin, symbol=symbol, name=name, source=source)


def quote_currency(db: Session | None, symbol: str, *, hint: str | None = None) -> str:
    """The unit *symbol*'s stored prices are quoted in (may be a minor unit such as GBp)."""
    return resolve_quote_currency(db, symbol, hint=hint)
