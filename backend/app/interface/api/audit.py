"""Audit log API endpoints."""

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, field_validator
from sqlalchemy.orm import Session

from app.foundation.models.entities import AuditLog, User
from app.foundation.auth import current_user
from app.foundation.core.db import get_db
from app.foundation import audit as audit_service

router = APIRouter(prefix="/api/audit", tags=["audit"])


class AuditEventResponse(BaseModel):
    id: str
    user_id: str
    event_type: str
    source: str
    severity: str
    message: str
    payload_json: str
    correlation_id: str | None
    created_at: str

    model_config = ConfigDict(from_attributes=True)

    @field_validator("created_at", mode="before")
    @classmethod
    def _iso(cls, value: Any) -> Any:
        # The column is a datetime; the contract has always been a string.
        return value.isoformat() if isinstance(value, datetime) else value


@router.get("", response_model=list[AuditEventResponse])
def list_audit_events(
    event_type: str | None = None,
    source: str | None = None,
    severity: str | None = None,
    limit: int = Query(100, ge=1, le=1000),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> list[AuditLog]:
    """List audit events with optional filters."""
    return audit_service.read_audit_events(
        db,
        user_id=user.id,
        event_type=event_type,
        source=source,
        severity=severity,
        limit=limit,
    )
