"""The weekly spotlight (shown as a card on Home, printable to PDF from there)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.decision.weekly_spotlight import build
from app.foundation.auth import current_user
from app.foundation.core.db import get_db
from app.foundation.models.entities import User

router = APIRouter(prefix="/api/spotlight", tags=["spotlight"])


@router.get("")
def spotlight(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    """The week at a glance: market, Discover's calls with their track record, the book's headline exposures."""
    return build(db, user.id)
