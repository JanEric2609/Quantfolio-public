"""A family member's own DKB link: save the login, update, remove.

Read-only FinTS, same as the owner's. The login is stored encrypted for this
user only and is never returned. Updating needs a push approval in the
member's own DKB app.
"""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.foundation.auth import current_user
from app.foundation.core.db import get_db
from app.foundation.dkb import dkb_sync_service
from app.foundation.dkb import member_credentials
from app.foundation.models.entities import (
    ActivityLedgerEntry,
    BookPositionSnapshot,
    ConnectedAccount,
    DkbAccount,
    DkbSyncLog,
    Expense,
    Holding,
    Portfolio,
    TaxLedgerEvent,
    User,
)
from app.foundation.portfolio_service import invalidate_wealth_cache
from app.foundation.schemas import DkbSyncResponse

router = APIRouter(prefix="/api/me/dkb", tags=["family"])


def member(user: User = Depends(current_user)) -> User:
    if user.role != "family":
        raise HTTPException(status_code=403, detail="Only for family accounts")
    return user


class DkbLinkOut(BaseModel):
    connected: bool
    last_synced: datetime | None = None


class DkbLoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    pin: str = Field(min_length=1, max_length=64)

    @field_validator("username", "pin")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("must not be blank")
        return v


class Ok(BaseModel):
    ok: bool = True


def forget_synced_data(db: Session, user_id: str) -> None:
    """Drop everything the sync stored for this member: DKB accounts (positions and
    transactions cascade) and their copies in the wealth ledger (balance, IBAN,
    bookings, position history, dividend events), the expenses and holdings that
    came from the sync, and the sync logs. Anything entered by hand stays, and so
    do the daily totals of the value history."""
    db.query(Holding).filter(
        Holding.portfolio_id.in_(db.query(Portfolio.id).filter(Portfolio.user_id == user_id)),
        Holding.source == "dkb_sync",
    ).delete(synchronize_session=False)
    db.query(Expense).filter(Expense.user_id == user_id, Expense.source == "dkb_auto").delete(
        synchronize_session=False
    )
    db.query(DkbSyncLog).filter(DkbSyncLog.user_id == user_id).delete(synchronize_session=False)
    # The copies the wealth ledger keeps: left behind, the old balance stayed in the total.
    for model, source in (
        (ActivityLedgerEntry, "dkb"),
        (ConnectedAccount, "dkb"),
        (BookPositionSnapshot, "dkb"),
        (TaxLedgerEvent, "dkb_sync"),
    ):
        db.query(model).filter(model.user_id == user_id, model.source == source).delete(synchronize_session=False)
    for account in db.query(DkbAccount).filter(DkbAccount.user_id == user_id).all():
        db.delete(account)
    db.commit()
    invalidate_wealth_cache(user_id)


def _status(db: Session, user: User) -> DkbLinkOut:
    last = (
        db.query(DkbAccount.last_synced)
        .filter(DkbAccount.user_id == user.id, DkbAccount.last_synced.is_not(None))
        .order_by(DkbAccount.last_synced.desc())
        .first()
    )
    return DkbLinkOut(connected=member_credentials.has(db, user.id), last_synced=last[0] if last else None)


@router.get("", response_model=DkbLinkOut)
def link_status(user: User = Depends(member), db: Session = Depends(get_db)) -> DkbLinkOut:
    return _status(db, user)


@router.put("", response_model=DkbLinkOut)
def save_login(payload: DkbLoginIn, user: User = Depends(member), db: Session = Depends(get_db)) -> DkbLinkOut:
    """Save or replace the login. Another bank customer's login starts empty; a new PIN keeps the figures."""
    with dkb_sync_service.member_data_lock:  # a sync just storing its figures finishes first
        dkb_sync_service.cancel(user.id)
        previous = member_credentials.load(db, user.id)
        if previous is not None and previous[1]["username"] != payload.username:
            forget_synced_data(db, user.id)
        member_credentials.save(db, user.id, payload.username, payload.pin)
    return _status(db, user)


@router.delete("", response_model=Ok)
def remove_login(user: User = Depends(member), db: Session = Depends(get_db)) -> Ok:
    """Delete the login and everything synced from DKB for this member."""
    with dkb_sync_service.member_data_lock:  # a sync just storing its figures finishes first
        dkb_sync_service.cancel(user.id)
        member_credentials.remove(db, user.id)
        forget_synced_data(db, user.id)
    return Ok()


def _response(session) -> DkbSyncResponse:
    return DkbSyncResponse(
        session_id=session.session_id,
        state=session.state,
        message=session.message,
        challenge=session.challenge,
        challenge_html=session.challenge_html,
        decoupled=session.decoupled,
        available_tan_methods=session.available_tan_methods,
        next_poll_after_seconds=session.next_poll_after_seconds,
        created_at=session.created_at,
        updated_at=session.updated_at,
        provider=session.provider,
        logs=[],  # wire logs stay out of a member's screen
        depot_unread=session.depot_unread,
    )


@router.post("/sync", response_model=DkbSyncResponse)
def sync(user: User = Depends(member), db: Session = Depends(get_db)) -> DkbSyncResponse:
    """Update now. The service skips a second run on the same day."""
    return _response(dkb_sync_service.trigger(db, user.id))


@router.get("/sync/status", response_model=DkbSyncResponse)
def sync_status(session_id: str, user: User = Depends(member)) -> DkbSyncResponse:
    session = dkb_sync_service.get_for_user(session_id, user.id)
    if session is None:
        raise HTTPException(status_code=404, detail="Unknown DKB sync session")
    return _response(session)
