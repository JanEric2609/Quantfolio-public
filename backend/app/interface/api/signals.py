"""Unified signals (book core P1): the latest signal per producer and instrument, read-only."""
from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.foundation.auth import current_user
from app.foundation.core.db import get_db
from app.foundation.models.entities import Instrument, PaperPortfolio, Signal, User

router = APIRouter(prefix="/api/signals", tags=["signals"])


@router.get("/recent")
def recent(
    ticker: str | None = Query(default=None, max_length=24),
    limit: int = Query(default=20, ge=1, le=100),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Newest signals across every producer; ``ticker`` narrows to one instrument (by symbol or ticker)."""
    q = select(Signal).order_by(Signal.ts.desc()).limit(limit)
    if ticker:
        t = ticker.strip().upper()
        keys = [f"sym:{t}"] + [i.key for i in db.scalars(select(Instrument).where(
            Instrument.symbols_json.like(f'%"{t}"%')))]
        q = q.where(or_(*[Signal.instrument_key == k for k in keys]))
    rows = list(db.scalars(q))
    names = {i.key: i for i in db.scalars(select(Instrument).where(
        Instrument.key.in_({r.instrument_key for r in rows})))} if rows else {}
    paper_ids = {r.strategy_id.split(":", 1)[1] for r in rows if r.strategy_id.startswith("paper:")}
    paper_names = {p.id: p.name for p in db.scalars(select(PaperPortfolio).where(PaperPortfolio.id.in_(paper_ids)))} \
        if paper_ids else {}
    return {"signals": [{
        "id": r.id, "strategy_id": r.strategy_id,
        "strategy_label": _label(r.strategy_id, paper_names), "instrument_key": r.instrument_key,
        "instrument_name": names[r.instrument_key].name if r.instrument_key in names else None,
        "symbols": json.loads(names[r.instrument_key].symbols_json) if r.instrument_key in names else {},
        "direction": r.direction, "conviction": float(r.conviction),
        "stop_price": float(r.stop_price) if r.stop_price is not None else None,
        "target_price": float(r.target_price) if r.target_price is not None else None,
        "ts": r.ts.isoformat(),
    } for r in rows]}


def _label(strategy_id: str, paper_names: dict[str, str]) -> str:
    if strategy_id.startswith("paper:"):
        name = paper_names.get(strategy_id.split(":", 1)[1])
        return f"Paper: {name}" if name else "Paper portfolio"
    return strategy_id.replace("_", " ").replace(":", " ")
