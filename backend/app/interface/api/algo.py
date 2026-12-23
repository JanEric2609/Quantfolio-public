"""Algorithmic-trading section (ADR 0029): a read-only overview. No order path, no write endpoint."""
from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.foundation.auth import current_user
from app.foundation.core.db import get_db
from app.foundation.models.entities import LadderCandidate, LadderEvidenceDaily, User
from app.lab.algo_lab import calendar_rows, pooled_e_bh, shrinkage_diagnostic, years_to_detect
from app.lab.forward_lab import stored_summary as forward_lab_summary
from app.lab.algo_lab import cards as algo_cards

router = APIRouter(prefix="/api/algo", tags=["algo"])

SHARPES = (0.5, 1.0, 1.5)


@router.get("/overview")
def overview(user: User = Depends(current_user)) -> dict[str, Any]:
    """Draft cards, the candidates not carded, and how long a verdict would take. Nothing is funded."""
    return {
        "status": algo_cards.STATUS,
        "paper_only": True,
        "funded_candidates": 0,
        "family": algo_cards.FAMILY,
        "max_arms": algo_cards.MAX_ARMS,
        "cards": algo_cards.localised(algo_cards.CARDS),
        "not_carded": algo_cards.localised(algo_cards.NOT_CARDED),
        "sunset": calendar_rows(date.today()),
        "paper_cells": algo_cards.localised(algo_cards.PAPER_CELLS),
        "years_to_detect": [
            {"sharpe": s, "years": round(years_to_detect(s, trials=algo_cards.MAX_ARMS, alt_se=True), 1),
             "years_single_arm": round(years_to_detect(s, alt_se=True), 1)}
            for s in SHARPES
        ],
        "note": "Research only. Intraday and event rules stay on the paper desk as measured nulls (ADR 0027, 0028).",
    }


_Z90 = 1.645


def _ladder_e_values(db: Session, user_id: str) -> dict[str, float]:
    """The skill e-value each live ladder candidate holds today (valid at any stopping time)."""
    out: dict[str, float] = {}
    for cand in db.query(LadderCandidate).filter(
        LadderCandidate.user_id == user_id, LadderCandidate.retired_at.is_(None)
    ):
        latest = (
            db.query(LadderEvidenceDaily.e_skill)
            .filter(LadderEvidenceDaily.candidate_id == cand.id, LadderEvidenceDaily.e_skill.is_not(None))
            .order_by(LadderEvidenceDaily.day.desc())
            .first()
        )
        value = latest[0] if latest else None
        out[f"{cand.slot} (epoch {cand.epoch})"] = float(value) if value is not None else 1.0
    return out


@router.get("/pooled-evidence")
def pooled_evidence(db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict[str, Any]:
    """One e-BH over the forward-lab signals and the ladder candidates, plus the shrinkage view (A6).

    Read-only; the page is `/algo`. Nothing here gates money.
    """
    forward = forward_lab_summary(db)
    signals = [s for s in forward.get("signals", []) if s.get("days")]
    families = {
        "forward lab": {s["label"]: float(s["e_skill"]) for s in forward.get("signals", [])},
        "ladder": _ladder_e_values(db, user.id),
    }
    pooled = pooled_e_bh({k: v for k, v in families.items() if v})
    effects: list[float] = []
    ses: list[float] = []
    names: list[str] = []
    for s in signals:
        ci = s.get("ci90_daily")
        if s.get("mean_daily") is None or not ci:
            continue
        effects.append(float(s["mean_daily"]))
        ses.append((float(ci[1]) - float(ci[0])) / (2 * _Z90))
        names.append(s["label"])
    shrink = shrinkage_diagnostic(effects, ses)
    if shrink:
        shrink["rows"] = [
            {"name": n, "raw_daily": e, "shrunk_daily": h}
            for n, e, h in zip(names, effects, shrink.pop("shrunk"), strict=True)
        ]
    return {
        **pooled,
        "shrinkage": shrink,
        "note": "Each e-value is the one the test holds today; e-processes stay valid whenever you look. Diagnostic only.",
    }
