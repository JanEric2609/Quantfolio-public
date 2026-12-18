"""Invite links: the owner invites, the invited person creates their own account.

The token is random, shown once and stored only as a SHA-256 hash. An invite
works once, expires after ``INVITE_DAYS`` and creates a family-role account
(``foundation/family.py``), so the invited person never reaches owner data.
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.foundation import family
from app.foundation.models.entities import Invite, User

INVITE_DAYS = 7


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def create_invite(db: Session, owner: User, language: str = "de", label: str | None = None) -> tuple[Invite, str]:
    if language not in family.LANGUAGES:
        raise HTTPException(status_code=422, detail="Unknown language")
    token = secrets.token_urlsafe(24)
    invite = Invite(
        token_hash=_hash(token),
        language=language,
        label=(label or "").strip()[:80] or None,
        created_by=owner.id,
        expires_at=datetime.now(timezone.utc) + timedelta(days=INVITE_DAYS),
    )
    db.add(invite)
    db.commit()
    return invite, token


def open_invites(db: Session) -> list[Invite]:
    now = datetime.now(timezone.utc)
    rows = db.query(Invite).filter(Invite.used_at.is_(None)).order_by(Invite.created_at.desc()).all()
    return [r for r in rows if _aware(r.expires_at) > now]


def revoke_invite(db: Session, invite_id: str) -> None:
    invite = db.get(Invite, invite_id)
    if invite is None or invite.used_at is not None:
        raise HTTPException(status_code=404, detail="Invite not found")
    db.delete(invite)
    db.commit()


def _find_valid(db: Session, token: str) -> Invite | None:
    invite = db.query(Invite).filter(Invite.token_hash == _hash(token)).first()
    if invite is None or invite.used_at is not None or _aware(invite.expires_at) <= datetime.now(timezone.utc):
        return None
    return invite


def check_invite(db: Session, token: str) -> Invite:
    invite = _find_valid(db, token)
    if invite is None:
        raise HTTPException(status_code=404, detail="This invite is invalid, used or expired")
    return invite


def accept_invite(db: Session, token: str, username: str, password: str) -> User:
    invite = check_invite(db, token)
    # Claim first so two parallel requests cannot both use one invite.
    claimed = (
        db.query(Invite)
        .filter(Invite.id == invite.id, Invite.used_at.is_(None))
        .update({Invite.used_at: datetime.now(timezone.utc)}, synchronize_session=False)
    )
    if claimed != 1:
        db.rollback()
        raise HTTPException(status_code=404, detail="This invite is invalid, used or expired")
    db.commit()
    try:
        user = family.create_family_user(db, username, password, invite.language)
    except Exception as exc:
        # Username taken or too short, a username race, or a DB hiccup: give the
        # invite back so the link is not wasted, then report what happened.
        db.rollback()
        db.execute(update(Invite).where(Invite.id == invite.id).values(used_at=None))
        db.commit()
        if isinstance(exc, IntegrityError):
            raise HTTPException(status_code=409, detail="Username already taken") from exc
        raise
    db.execute(update(Invite).where(Invite.id == invite.id).values(used_by=user.id))
    db.commit()
    return user
