"""Database size by table (roadmap L2), read-only, for Settings > Status."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.foundation.auth import current_user
from app.foundation.core.db import get_db
from app.foundation.db_sizes import table_sizes
from app.foundation.models.entities import User

router = APIRouter(prefix="/api/status", tags=["status"])


@router.get("/db-sizes")
def db_sizes(db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict[str, Any]:
    """Total database size and the largest tables with their row counts."""
    return table_sizes(db)
