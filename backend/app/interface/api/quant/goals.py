"""Goals API endpoints — goal-based portfolio construction, Monte Carlo, contributions, rebalancing, lifecycle."""

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.foundation.core.db import get_db
from app.foundation.models.entities import Goal, User
from app.foundation.auth import current_user
from app.interface.api.params import LimitQuery

router = APIRouter(tags=["quant-goals"])


@router.get("/goals/{goal_id}/portfolio")
def goal_portfolio(
    goal_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    from app.foundation.goal_optimizer import build_goal_portfolio
    return build_goal_portfolio(db, user.id, goal_id)


@router.get("/goals")
def list_goals(limit: LimitQuery = 200, db: Session = Depends(get_db), user: User = Depends(current_user)) -> list[dict[str, Any]]:
    goals = db.query(Goal).filter(Goal.user_id == user.id).order_by(Goal.created_at.desc()).limit(max(1, min(limit, 1000))).all()
    return [
        {
            "id": g.id,
            "title": g.title,
            "target_amount": str(g.target_amount) if g.target_amount is not None else None,
            "target_date": g.target_date.isoformat() if g.target_date else None,
            "progress": str(g.progress) if g.progress is not None else None,
            "risk_tolerance": g.risk_tolerance,
            "asset_class_targets": g.asset_class_targets,
            "monthly_contribution": str(g.monthly_contribution) if g.monthly_contribution is not None else None,
            "notes": g.notes,
            "created_at": g.created_at.isoformat() if g.created_at else None,
        }
        for g in goals
    ]


@router.get("/goals/contribution")
def goal_contribution(
    monthly_income: float | None = Query(None, description="Monthly net income"),
    monthly_expenses: float | None = Query(None, description="Monthly fixed expenses"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    from app.foundation.goal_optimizer import contribution_optimizer

    return contribution_optimizer(
        db, user.id,
        monthly_income=monthly_income,
        monthly_expenses=monthly_expenses,
    )


@router.get("/goals/rebalance")
def goal_rebalance(
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    from app.foundation.goal_optimizer import rebalance_with_goals
    return rebalance_with_goals(db, user.id)
