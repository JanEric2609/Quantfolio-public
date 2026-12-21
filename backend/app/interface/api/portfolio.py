"""Portfolio API — single owner of the ``/api/portfolio`` route namespace.

The advisor sub-namespace (``/api/portfolio/advisor/*``) lives in
``app.interface.api.portfolio_advisor`` as a separate router: its handler volume exceeds
the consolidation size budget and FastAPI's include semantics would prepend the
parent router's ``portfolio`` tag to its ``portfolio-advisor`` tag, drifting the
OpenAPI snapshot. See docs/archive/audits Wave 6 evidence for the tag-semantics proof.
"""

import logging
from datetime import date, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.foundation.core.db import get_db
from app.foundation.models.entities import ASSET_TYPES, ActivityLedgerEntry, Asset, ConnectedAccount, Holding, PortfolioSnapshot, Security, TargetAllocation, TransactionLog, WatchlistItem, User
from app.foundation.schemas import HoldingIn, HoldingOut, TransactionIn, TransactionOut, TransactionUpdate, WatchlistIn, WatchlistAlertIn, WatchlistOut
from app.foundation.schemas.common import TargetAllocationItem
from app.foundation.auth import current_user
from app.foundation.portfolio_service import allocation_by_asset_type, dkb_availability, main_portfolio, wealth_summary
from app.foundation.tax import german_tax_hints
from app.interface.api.params import DaysQuery, ROWS_BOUND

logger = logging.getLogger(__name__)


def _safe_float(value, default: float = 0.0) -> float:
    """Cast numeric ORM fields to float, defaulting on None or conversion failure.

    Used by endpoints that must remain resilient against partially-populated rows
    (e.g. snapshots with NULL numeric columns) so that a single bad row never
    crashes the whole response.
    """
    if value is None:
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _serialize_account(account: ConnectedAccount) -> dict[str, Any]:
    return {
        "id": account.id,
        "source": account.source,
        "name": account.name,
        "institution": account.institution,
        "type": account.account_type,
        "iban": account.iban,
        "balance": _safe_float(account.balance),
        "currency": account.currency,
        "last_synced": account.last_synced.isoformat() if account.last_synced else None,
    }


def _serialize_activity(entry: ActivityLedgerEntry) -> dict[str, Any]:
    return {
        "id": entry.id,
        "connected_account_id": entry.connected_account_id,
        "source": entry.source,
        "activity_type": entry.activity_type,
        "date": entry.date.isoformat(),
        "amount": _safe_float(entry.amount),
        "currency": entry.currency,
        "description": entry.description,
        "isin": entry.isin,
        "symbol": entry.symbol,
        "quantity": _safe_float(entry.quantity) if entry.quantity is not None else None,
        "price": _safe_float(entry.price) if entry.price is not None else None,
        "review_state": entry.review_state,
    }


router = APIRouter(prefix="/api/portfolio", tags=["portfolio"])


@router.get("/holdings", response_model=list[HoldingOut])
def list_holdings(
    limit: int = Query(500, ge=1, le=2000),
    offset: Annotated[int, Query(ge=0), ROWS_BOUND] = 0,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> list[HoldingOut]:
    portfolio = main_portfolio(db, user.id)
    holdings = (
        db.query(Holding)
        .filter(Holding.portfolio_id == portfolio.id)
        .order_by(Holding.name.asc())
        .limit(limit)
        .offset(offset)
        .all()
    )
    out = [HoldingOut.model_validate(h) for h in holdings]
    ters = _ter_by_isin(db, [h.isin for h in out if h.isin])
    for row in out:
        row.ter_pct = ters.get(row.isin) if row.isin else None
    return out


def _ter_by_isin(db: Session, isins: list[str]) -> dict[str, float]:
    """Yearly fund cost in percent per ISIN: the security master first, else the best-known listing (``Asset``)."""
    if not isins:
        return {}
    found: dict[str, float] = {}
    for isin, ter in db.query(Security.isin, Security.ter).filter(Security.isin.in_(isins), Security.ter.isnot(None)):
        found[isin] = float(ter)
    missing = [i for i in isins if i not in found]
    if missing:
        for isin, ter in db.query(Asset.isin, Asset.ter).filter(Asset.isin.in_(missing), Asset.ter.isnot(None)):
            found.setdefault(isin, float(ter))
    return found


@router.get("/instrument-search")
def instrument_search(
    q: Annotated[str, Query(min_length=2, max_length=60)],
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    """Funds and shares matching a name, symbol or ISIN, for the add-holding form (public instrument data only)."""
    from sqlalchemy import func, or_

    term = q.strip().lower()
    if len(term) < 2:
        return []
    like = f"%{term}%"
    rows = (
        db.query(Asset)
        .filter(or_(func.lower(Asset.name).like(like), func.lower(Asset.symbol).like(like), func.lower(Asset.isin).like(f"{term}%")))
        .order_by(Asset.name.asc())
        .limit(40)
        .all()
    )
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for a in rows:
        key = a.isin or f"{a.symbol}:{a.exchange}"
        if key in seen:
            continue
        seen.add(key)
        out.append({"isin": a.isin, "ticker": a.symbol, "name": a.name, "asset_type": a.asset_type, "currency": a.currency})
        if len(out) >= 8:
            break
    return out


def _refuse_duplicate_isin(db: Session, portfolio_id: str, isin: str | None, *, except_id: str | None = None) -> None:
    """409 when the portfolio already holds *isin* (one row per ISIN, enforced by a unique index)."""
    if isin is None:
        return
    query = db.query(Holding.id).filter(Holding.portfolio_id == portfolio_id, Holding.isin == isin)
    if except_id is not None:
        query = query.filter(Holding.id != except_id)
    if query.first() is not None:
        raise HTTPException(status_code=409, detail=f"There is already a holding with ISIN {isin}. Edit that one instead.")


@router.post("/holdings", response_model=HoldingOut)
def create_holding(payload: HoldingIn, user: User = Depends(current_user), db: Session = Depends(get_db)) -> HoldingOut:
    portfolio = main_portfolio(db, user.id)
    _refuse_duplicate_isin(db, portfolio.id, payload.isin)
    holding = Holding(
        portfolio_id=portfolio.id,
        **payload.model_dump(),
        dkb_available=dkb_availability(payload.isin),
    )
    db.add(holding)
    db.commit()
    db.refresh(holding)
    return HoldingOut.model_validate(holding)


@router.put("/holdings/{holding_id}", response_model=HoldingOut)
def update_holding(
    holding_id: str,
    payload: HoldingIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> HoldingOut:
    portfolio = main_portfolio(db, user.id)
    holding = db.get(Holding, holding_id)
    if holding is None or holding.portfolio_id != portfolio.id:
        raise HTTPException(status_code=404, detail="Holding not found")
    _refuse_duplicate_isin(db, portfolio.id, payload.isin, except_id=holding.id)
    for key, value in payload.model_dump().items():
        setattr(holding, key, value)
    holding.dkb_available = dkb_availability(payload.isin)
    db.commit()
    db.refresh(holding)
    return HoldingOut.model_validate(holding)


@router.delete("/holdings/{holding_id}")
def delete_holding(holding_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict[str, str]:
    portfolio = main_portfolio(db, user.id)
    holding = db.get(Holding, holding_id)
    if holding is None or holding.portfolio_id != portfolio.id:
        raise HTTPException(status_code=404, detail="Holding not found")
    db.delete(holding)
    db.commit()
    return {"message": "Holding deleted"}


@router.get("/wealth")
def wealth(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    return wealth_summary(db, user.id)


@router.get("/xray")
def xray(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    """Currency, country and sector exposure of the real book with funds opened up (shown on Portfolio > Risk)."""
    from app.foundation.xray import book_xray

    return book_xray(db, user.id)


@router.get("/stress")
def stress(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    """What known bad markets, a dollar move and a fall back to the money put in would do to the real book (Portfolio > Risk)."""
    from app.foundation.scenario_stress import book_stress

    return book_stress(db, user.id)


@router.get("/stress/replay")
def stress_replay(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    """Today's weights replayed through past crises, each holding on its own prices where we have them (Portfolio > Risk stress card)."""
    from app.foundation.book_replay import book_replay

    return book_replay(db, user.id)


@router.get("/stress/tail")
def stress_tail(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    """One-day VaR and expected shortfall of today's weights with bootstrap ranges and a VaR backtest (Portfolio > Risk stress card)."""
    from app.foundation.tail_risk import book_tail_risk

    return book_tail_risk(db, user.id)


@router.get("/stress/factors")
def stress_factors(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    """Market falls by each holding's own sensitivity, and every holding's bad day on the same day (Portfolio > Risk stress card)."""
    from app.foundation.factor_stress import book_factor_stress

    return book_factor_stress(db, user.id)


@router.get("/dividends")
def dividends(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    """Announced and expected dividends of the holdings, and what was received in the last 12 months (Portfolio > Activity, Home)."""
    from app.foundation.dividend_calendar import dividend_calendar

    return dividend_calendar(db, user.id)


@router.get("/position-share")
def position_share_endpoint(
    ticker: str | None = Query(None, max_length=32), isin: str | None = Query(None, max_length=12),
    user: User = Depends(current_user), db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Whether the real book holds an instrument, and its share of the securities (the chip on an asset page)."""
    from app.foundation.position_share import position_share

    return position_share(db, user.id, ticker=ticker, isin=isin)


class JournalNoteIn(BaseModel):
    why: str
    horizon_months: int = 12


@router.get("/journal")
def trade_journal(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    """Recent real trades with the owner's one-line why and how each has done against MSCI World (Portfolio > Activity)."""
    from app.foundation.trade_journal import journal

    return journal(db, user.id)


@router.put("/journal/{activity_id}")
def put_journal_note(
    activity_id: str, body: JournalNoteIn, user: User = Depends(current_user), db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Write or replace the one-line why of one of your own trades."""
    from app.foundation.trade_journal import set_note

    try:
        row = set_note(db, user.id, activity_id, body.why, body.horizon_months)
    except LookupError:
        raise HTTPException(status_code=404, detail="No such trade.") from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return {"activity_id": row.activity_id, "why": row.why, "horizon_months": row.horizon_months}


@router.get("/snapshots")
def snapshots(days: DaysQuery = 30, user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    """Return the user's recent daily wealth snapshots for portfolio charts."""
    try:
        wealth_summary(db, user.id)  # side-effect: ensures today's snapshot exists
        bounded_days = max(1, min(days, 3650))
        start_date = date.today() - timedelta(days=bounded_days - 1)
        rows = (
            db.query(PortfolioSnapshot)
            .filter(PortfolioSnapshot.user_id == user.id, PortfolioSnapshot.date >= start_date)
            .order_by(PortfolioSnapshot.date.desc(), PortfolioSnapshot.created_at.desc())
            .all()
        )
        by_date = {}
        for row in rows:
            by_date.setdefault(row.date, row)
        result = []
        for row in sorted(by_date.values(), key=lambda item: item.date):
            null_fields = [f for f in ("total_value", "cash_value", "security_value") if getattr(row, f, None) is None]
            if null_fields:
                logger.warning("snapshot %s/%s has NULL fields: %s", user.id, row.date, null_fields)
            result.append({
                "date": row.date.isoformat(),
                "total_value": _safe_float(row.total_value),
                "cash_value": _safe_float(row.cash_value),
                "security_value": _safe_float(row.security_value),
                "currency": row.currency,
            })
        return result
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("snapshots endpoint failed for user %s: %s", getattr(user, "id", "?"), exc)
        return []


@router.get("/accounts")
def connected_accounts(user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    wealth_summary(db, user.id)
    rows = (
        db.query(ConnectedAccount)
        .filter(ConnectedAccount.user_id == user.id)
        .order_by(ConnectedAccount.source.asc(), ConnectedAccount.name.asc())
        .all()
    )
    return [_serialize_account(row) for row in rows]


@router.get("/activity")
def activity_ledger(user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    try:
        wealth_summary(db, user.id)  # side-effect: ensures today's snapshot exists
        rows = (
            db.query(ActivityLedgerEntry)
            .filter(ActivityLedgerEntry.user_id == user.id)
            .order_by(ActivityLedgerEntry.date.desc(), ActivityLedgerEntry.created_at.desc())
            .limit(200)
            .all()
        )
        return [_serialize_activity(row) for row in rows]
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("activity endpoint failed for user %s: %s", getattr(user, "id", "?"), exc)
        return []


@router.get("/watchlist", response_model=list[WatchlistOut])
def list_watchlist(
    limit: int = Query(500, ge=1, le=2000),
    offset: Annotated[int, Query(ge=0), ROWS_BOUND] = 0,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    return (
        db.query(WatchlistItem)
        .filter(WatchlistItem.user_id == user.id)
        .order_by(WatchlistItem.ticker.asc())
        .limit(limit)
        .offset(offset)
        .all()
    )


@router.post("/watchlist", response_model=WatchlistOut)
def add_watchlist(payload: WatchlistIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    item = WatchlistItem(user_id=user.id, **payload.model_dump())
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


@router.patch("/watchlist/{item_id}/alert", response_model=WatchlistOut)
def set_watchlist_alert(
    item_id: str,
    payload: WatchlistAlertIn,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    """Set or clear the buy-alert target price on a watchlist item."""
    item = db.get(WatchlistItem, item_id)
    if item is None or item.user_id != user.id:
        raise HTTPException(status_code=404, detail="Watchlist item not found")
    item.target_price = payload.target_price
    db.commit()
    db.refresh(item)
    return item


@router.delete("/watchlist/{item_id}")
def delete_watchlist(item_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict[str, str]:
    item = db.get(WatchlistItem, item_id)
    if item is None or item.user_id != user.id:
        raise HTTPException(status_code=404, detail="Watchlist item not found")
    db.delete(item)
    db.commit()
    return {"message": "Watchlist item deleted"}


@router.get("/transactions", response_model=list[TransactionOut])
def list_transactions(db: Session = Depends(get_db), user: User = Depends(current_user)) -> list[TransactionOut]:
    portfolio = main_portfolio(db, user.id)
    holding_ids = [row.id for row in db.query(Holding.id).filter(Holding.portfolio_id == portfolio.id).all()]
    if not holding_ids:
        return []
    rows = db.query(TransactionLog).filter(TransactionLog.holding_id.in_(holding_ids)).all()
    return [TransactionOut.model_validate(r) for r in rows]


@router.post("/transactions", response_model=TransactionOut)
def create_transaction(payload: TransactionIn, db: Session = Depends(get_db), user: User = Depends(current_user)) -> TransactionOut:
    portfolio = main_portfolio(db, user.id)
    holding = db.get(Holding, payload.holding_id)
    if holding is None or holding.portfolio_id != portfolio.id:
        raise HTTPException(status_code=404, detail="Holding not found")
    row = TransactionLog(**payload.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return TransactionOut.model_validate(row)


@router.put("/transactions/{transaction_id}", response_model=TransactionOut)
def update_transaction(
    transaction_id: str,
    payload: TransactionUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> TransactionOut:
    portfolio = main_portfolio(db, user.id)
    row = db.get(TransactionLog, transaction_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Transaction not found")
    holding = db.get(Holding, row.holding_id)
    if holding is None or holding.portfolio_id != portfolio.id:
        raise HTTPException(status_code=404, detail="Transaction not found")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(row, key, value)
    db.commit()
    db.refresh(row)
    return TransactionOut.model_validate(row)


@router.delete("/transactions/{transaction_id}")
def delete_transaction(transaction_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict[str, str]:
    portfolio = main_portfolio(db, user.id)
    row = db.get(TransactionLog, transaction_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Transaction not found")
    holding = db.get(Holding, row.holding_id)
    if holding is None or holding.portfolio_id != portfolio.id:
        raise HTTPException(status_code=404, detail="Transaction not found")
    db.delete(row)
    db.commit()
    return {"message": "Transaction deleted"}


@router.get("/tax/hints")
def tax_hints(db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict[str, Any]:
    return german_tax_hints(db, user.id)


# --- Target allocation (merged from app/api/target_allocation.py, Wave 6 W6.1;
# URLs unchanged: /api/portfolio/target-allocation[/drift]) ---

# Map holding-level asset types to target-level taxonomy
HOLDING_TYPE_TO_TARGET: dict[str, str | None] = {
    "stock": "equities",
    "etf": "equities",
    "bond": "bonds",
    "bond_etf": "bonds",
    "fund": "equities",
    "cash": "cash",
    "other": None,
}


def _serialize_target_allocation(row: TargetAllocation) -> dict[str, Any]:
    return {
        "id": row.id,
        "asset_type": row.asset_type,
        "target_pct": row.target_pct,
        "tolerance_pct": row.tolerance_pct,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


@router.get("/target-allocation")
def get_target_allocation(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, list[dict[str, Any]]]:
    rows = (
        db.query(TargetAllocation)
        .filter(TargetAllocation.user_id == user.id)
        .order_by(TargetAllocation.asset_type)
        .all()
    )
    return {"allocations": [_serialize_target_allocation(r) for r in rows]}


@router.put("/target-allocation")
def set_target_allocation(
    body: list[TargetAllocationItem],
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, list[dict[str, Any]]]:
    total = sum(item.target_pct for item in body)
    if abs(total - 100.0) > 0.01:
        raise HTTPException(
            status_code=400,
            detail=f"Target allocation percentages must sum to 100.0 (got {total:.2f})",
        )
    types = [item.asset_type for item in body]
    if len(types) != len(set(types)):
        # One row per asset class (a unique key); a repeat used to reach the
        # database and fail there as a 500.
        raise HTTPException(status_code=400, detail="Each asset class may appear only once")
    db.query(TargetAllocation).filter(TargetAllocation.user_id == user.id).delete()
    rows: list[TargetAllocation] = []
    for item in body:
        rows.append(
            TargetAllocation(
                user_id=user.id,
                asset_type=item.asset_type,
                target_pct=item.target_pct,
                tolerance_pct=item.tolerance_pct,
            )
        )
    db.add_all(rows)
    db.commit()
    for r in rows:
        db.refresh(r)
    return {"allocations": [_serialize_target_allocation(r) for r in rows]}


@router.get("/target-allocation/drift")
def get_drift(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Return current allocation mapped to target taxonomy, targets, and drift.

    The ``sleeves`` section reports the monthly plan's sleeve targets
    (core/tilt/satellite from ``decision.monthly_plan``) — the single place
    that defines targets (ADR 0019 §1) — next to the hand-set asset-taxonomy
    figures above it, so the two can be checked against each other.
    """
    portfolio = main_portfolio(db, user.id)
    holdings = db.query(Holding).filter(Holding.portfolio_id == portfolio.id).all()
    raw = allocation_by_asset_type(holdings)

    # Map holding-level asset types to target-level taxonomy
    current: dict[str, float] = {}
    for holding_type, pct in raw.items():
        target_type = HOLDING_TYPE_TO_TARGET.get(holding_type)
        if target_type:
            current[target_type] = current.get(target_type, 0.0) + pct

    # Fill in missing asset types with 0
    for at in ASSET_TYPES:
        current.setdefault(at, 0.0)

    rows = (
        db.query(TargetAllocation)
        .filter(TargetAllocation.user_id == user.id)
        .all()
    )
    target_map: dict[str, Any] = {}
    for r in rows:
        target_map[r.asset_type] = {"target_pct": r.target_pct, "tolerance_pct": r.tolerance_pct}

    drift: dict[str, float] = {}
    for at in ASSET_TYPES:
        curr = current.get(at, 0.0)
        tgt = target_map.get(at, {})
        drift[at] = round(curr - tgt.get("target_pct", 0.0), 2)

    from app.decision.monthly_plan import sleeve_plan

    sleeves = sleeve_plan(db, user.id)

    return {
        "current": current,
        "targets": [_serialize_target_allocation(r) for r in rows],
        "drift": drift,
        "sleeves": {
            "targets": sleeves["targets"],
            "unlocked": sleeves["unlocked"],
            "labels": sleeves["labels"],
            "band_pp": sleeves["band_pp"],
        },
    }
