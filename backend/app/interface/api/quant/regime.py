"""Regime API endpoints — current regime, factor weights, regime gate."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.foundation.core.db import get_db
from app.foundation.models.entities import User
from app.foundation.auth import current_user
from app.lab.regime import get_or_refresh_regime

router = APIRouter(tags=["quant-regime"])


@router.get("/regime/current")
def current_regime(db: Session = Depends(get_db), _user: User = Depends(current_user)) -> dict[str, Any]:
    return get_or_refresh_regime(db)


@router.get("/regime/factor-weights")
def regime_factor_weights(db: Session = Depends(get_db), _user: User = Depends(current_user)) -> dict[str, Any]:
    from app.lab.regime.gate import get_regime_adjusted_weights

    try:
        return get_regime_adjusted_weights(db)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Regime data unavailable: {exc}")
