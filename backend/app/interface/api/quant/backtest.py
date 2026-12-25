"""Backtest API: one timing rule on one instrument, in EUR, judged against luck."""

import json
import logging
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.foundation.auth import current_user
from app.foundation.broker_fees import BACKTEST_COMMISSION_BPS, BACKTEST_SLIPPAGE_BPS
from app.foundation.core.db import get_db
from app.foundation.family import FAMILY_ROLE, get_preferences
from app.foundation.lang import current_lang, use_lang
from app.foundation.models.entities import BacktestResult, User
from app.foundation.quant_metrics import MEMBER_TRIAL_PREFIX
from app.lab.quant_lab import run_strategy_backtest, strategy_catalog

router = APIRouter(tags=["quant-backtest"])
logger = logging.getLogger(__name__)


class BacktestRunRequest(BaseModel):
    ticker: str = Field(min_length=1, max_length=32)
    strategy: str = "trend"
    params: dict[str, float] = Field(default_factory=dict)
    years: int = Field(default=10, ge=2, le=20)
    commission_bps: float = Field(default=BACKTEST_COMMISSION_BPS, ge=0, le=200)
    spread_bps: float = Field(default=BACKTEST_SLIPPAGE_BPS, ge=0, le=200)
    fund_class: Literal["aktien", "misch", "immobilien", "other"] = "other"
    apply_tax: bool = True

    @field_validator("ticker", "strategy")
    @classmethod
    def _no_control_chars(cls, value: str) -> str:
        # A NUL (or any control character) reaches Postgres in the recorded run and raises DataError (500);
        # SQLite accepts it, so only production showed it.
        if any(ord(c) < 32 or ord(c) == 127 for c in value):
            raise ValueError("control characters are not allowed")
        if len(value) > 40:
            raise ValueError("too long")
        return value


@router.get("/backtest/strategies")
def backtest_strategies(_user: User = Depends(current_user)) -> list[dict[str, Any]]:
    return strategy_catalog()


@router.post("/backtest/run")
def backtest_run(
    payload: BacktestRunRequest,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    """Run the rule, record it as a trial and return the three lines with DSR, PBO and a verdict."""
    # A member's runs are a search of their own: they never raise the bar for the owner's evidence.
    member = user.role == FAMILY_ROLE
    own: dict[str, Any] = {"trial_context": f"{MEMBER_TRIAL_PREFIX}{user.id}"} if member else {}
    try:
        # A write is composed in English; a member reads it in their own language.
        with use_lang(get_preferences(db, user)["language"] if member else current_lang()):
            result = run_strategy_backtest(
                db, payload.ticker, payload.strategy, payload.params, years=payload.years,
                commission_bps=payload.commission_bps, spread_bps=payload.spread_bps,
                fund_class=payload.fund_class, apply_tax=payload.apply_tax, **own,
            )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if result.get("available"):
        summary = {k: v for k, v in result.items() if k not in ("series", "trades")}
        db.add(BacktestResult(
            user_id=user.id, ticker=result["ticker"], strategy=payload.strategy,
            params_json=payload.model_dump_json(), results_json=json.dumps(summary, default=str),
        ))
        db.commit()
    return result


# POST /backtest/strategy and POST /strategies/compare (the single-ticker
# pandas loop, local currency, traded on the signal's own close, no trial
# count) were removed on 2026-10-04; /backtest/run replaces both.
