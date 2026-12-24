"""ISIN \u2192 ticker resolution for DKB positions.

Resolution chain:

1. ``isin_ticker_overrides`` public setting (JSON dict ISIN \u2192 ticker),
   layered over the built-in ``CANONICAL_ISIN_TICKERS`` (the lookup itself is ``foundation/isin_lookup.py``)
2. Direct ticker shortcut (all-alpha, \u22645 chars)
3. ``yfinance.Ticker(isin).info`` \u2192 ``symbol``
4. ``EtfUniverseProvider.lookup_by_isin`` \u2192 ``symbol``

Explicit mappings come first: yfinance picks an arbitrary listing (for
IE00B4L5Y983 it returns the USD-quoted London line ``IWDA.L``), so an
override consulted after it could never correct a mis-resolution.
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.foundation.isin_lookup import isin_ticker_overrides
from app.foundation.isin_lookup import resolve_isin as _try_resolve_isin
from app.foundation.live_positions import manual_holdings_filter
from app.foundation.models.entities import BrokerPosition, DkbAccount, DkbPosition, Holding, Portfolio

logger = logging.getLogger(__name__)


def resolve_isin_to_ticker(db: Session, user_id: str) -> dict[str, Any]:
    """Attempt to resolve tickers for positions and holdings that only have an ISIN.

    Covers DKB positions, every broker in ``broker_positions`` (Scalable
    Capital) and holdings entered by hand: without a ticker nothing ever
    prices those, so they stay at their purchase price. Also re-points positions whose stored ticker disagrees with an
    explicit pin. Returns a dict with ``resolved``, ``unresolved``,
    ``remapped`` and ``details`` keys.
    """
    accounts = db.execute(
        select(DkbAccount.id).where(DkbAccount.user_id == user_id)
    ).scalars().all()
    broker_rows = db.execute(
        select(BrokerPosition).where(BrokerPosition.user_id == user_id)
    ).scalars().all()

    # A synced holding (the bridge's mirror) takes its ticker from the position itself.
    manual_rows = db.execute(
        select(Holding).join(Portfolio, Portfolio.id == Holding.portfolio_id).where(
            Portfolio.user_id == user_id,
            manual_holdings_filter(),
            Holding.isin.is_not(None), Holding.isin != "",
            or_(Holding.ticker.is_(None), Holding.ticker == ""),
        )
    ).scalars().all()

    if not accounts and not broker_rows and not manual_rows:
        return {"resolved": 0, "unresolved": 0, "remapped": 0, "details": []}

    # Re-point positions whose stored ticker disagrees with an explicit pin
    # (e.g. IWDA.L resolved by yfinance before the pin existed). Runs every
    # price refresh, so a new override takes effect without a DKB re-sync.
    pins = isin_ticker_overrides(db)
    remapped = 0
    details: list[dict[str, Any]] = []
    pinned_positions: list[Any] = []
    if accounts:
        pinned_positions = list(db.execute(
            select(DkbPosition).where(
                DkbPosition.account_id.in_(accounts),
                DkbPosition.isin.in_(list(pins)),
            )
        ).scalars().all())
    pinned_positions += [p for p in broker_rows if p.isin and p.isin.upper() in pins]
    for pos in pinned_positions:
        target = pins[pos.isin.upper()]
        if pos.ticker and pos.ticker.upper() != target:
            details.append({"isin": pos.isin, "ticker": target, "previous": pos.ticker, "status": "remapped"})
            pos.ticker = target
            remapped += 1
    if remapped:
        db.commit()
        logger.info("Re-pointed %d position(s) to pinned tickers for user %s", remapped, user_id)

    positions: list[Any] = []
    if accounts:
        positions = list(db.execute(
            select(DkbPosition).where(
                DkbPosition.account_id.in_(accounts),
                or_(DkbPosition.ticker.is_(None), DkbPosition.ticker == ""),
            )
        ).scalars().all())
    positions += [p for p in broker_rows if not p.ticker]
    positions += list(manual_rows)

    if not positions:
        return {"resolved": 0, "unresolved": 0, "remapped": remapped, "details": details}

    # A ticker another synced position already carries for the same ISIN is
    # reused before any network lookup, so both brokers price off one listing.
    known: dict[str, str] = {}
    if accounts:
        for isin, ticker in db.execute(
            select(DkbPosition.isin, DkbPosition.ticker).where(
                DkbPosition.account_id.in_(accounts), DkbPosition.ticker.is_not(None), DkbPosition.ticker != ""
            )
        ).all():
            known.setdefault(str(isin).upper(), ticker)
    for p in broker_rows:
        if p.ticker:
            known.setdefault(p.isin.upper(), p.ticker)

    resolved = 0
    unresolved = 0

    for pos in positions:
        ticker = known.get((pos.isin or "").upper()) or _try_resolve_isin(pos.isin, db)
        if ticker:
            pos.ticker = ticker
            known.setdefault((pos.isin or "").upper(), ticker)
            resolved += 1
            details.append({"isin": pos.isin, "ticker": ticker, "status": "resolved"})
        else:
            unresolved += 1
            details.append({"isin": pos.isin, "ticker": None, "status": "unresolved"})

    if resolved:
        db.commit()
        logger.info(
            "Resolved %d ISIN\u2192ticker for user %s (%d unresolved)",
            resolved,
            user_id,
            unresolved,
        )

    return {"resolved": resolved, "unresolved": unresolved, "remapped": remapped, "details": details}
