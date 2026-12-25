"""Admin-only updater: queue a host-side deploy (ADR 0030). No command input, only a mode."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.foundation import app_updater
from app.foundation.audit import write_audit_event
from app.foundation.auth import require_admin
from app.foundation.core.db import get_db
from app.foundation.models.entities import User

router = APIRouter(prefix="/api/admin/updater", tags=["updater"])


class UpdaterRunRequest(BaseModel):
    mode: Literal["check", "update", "update_llm"]


class UpdaterState(BaseModel):
    configured: bool
    state: str
    busy: bool
    status: dict[str, Any] | None = None
    pending: dict[str, Any] | None = None
    progress: dict[str, Any] | None = None


@router.get("", response_model=UpdaterState)
def get_updater(_: User = Depends(require_admin)) -> dict[str, Any]:
    return app_updater.current_state()


@router.post("/run", response_model=UpdaterState, status_code=202)
def run_updater(body: UpdaterRunRequest, user: User = Depends(require_admin), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        req = app_updater.request_run(body.mode, user.id)
    except app_updater.UpdaterNotInstalled:
        raise HTTPException(status_code=409, detail="The host updater is not installed (see docs/runbooks/in-app-updater.md).") from None
    except app_updater.UpdaterBusy:
        raise HTTPException(status_code=409, detail="An update is already queued or running.") from None
    write_audit_event(
        db, user.id, "updater_requested", "updater", severity="warning" if body.mode != "check" else "info",
        message=f"Updater requested: {body.mode}", payload_json={"mode": body.mode, "request_id": req["id"]},
    )
    return app_updater.current_state()
