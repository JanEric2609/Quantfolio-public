"""How far does a price move after each kind of news? Scaffolding for the per-event-type table (roadmap A5).

Every stored wire item (``news_wire_items``) that names exactly one stock of the MSCI World panel, is about that
company and carries an event type, is joined to the panel's closes: the move over the first, second and third
session from the publication date (cumulative, day 0 / 1 / 2), minus the benchmark's move over the same days.
Closes are the panel's, so day 0 is the first session on or after the publication date, measured from the close
before it; an item published after the close therefore shows up in day 1. This is a ranking of alert importance
(how big a move follows an event type), not alpha: only the size and, for rated direction, the agreement count.
Forward only: rows exist from the day event types were first stored (2026-12-08), so no memorised outcome is in them.
Analysis waits for about twelve weeks of rows (mid-March 2027); until then the table only counts.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from app.foundation.models.entities import NewsWireItem

HORIZONS = (0, 1, 2)
#: Items per event type before the table is more than a count.
MIN_ITEMS = 30


def reaction(panel: pd.DataFrame, bench: pd.Series, symbol: str, day: date) -> dict[int, float] | None:
    """Cumulative excess move for sessions 0..2 from *day*, or None when the window is not complete yet."""
    if symbol not in panel.columns:
        return None
    stamps = [date.fromisoformat(str(i)) for i in panel.index]
    before = [i for i, s in enumerate(stamps) if s < day]
    if not before or before[-1] + len(HORIZONS) >= len(stamps):
        return None
    b = before[-1]
    px, bx = panel[symbol], bench
    p0, b0 = px.iloc[b], bx.iloc[b]
    if not (np.isfinite(p0) and np.isfinite(b0)) or p0 <= 0 or b0 <= 0:
        return None
    out: dict[int, float] = {}
    for h in HORIZONS:
        p, q = px.iloc[b + 1 + h], bx.iloc[b + 1 + h]
        if not (np.isfinite(p) and np.isfinite(q)):
            return None
        out[h] = float(p / p0 - q / b0)
    return out


def table(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Per event type: items, mean absolute excess move per horizon, and how often a rated direction agreed."""
    by: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        by[r["event_type"]].append(r)
    out: dict[str, Any] = {}
    for ev, items in sorted(by.items()):
        entry: dict[str, Any] = {"n": len(items), "enough": len(items) >= MIN_ITEMS}
        for h in HORIZONS:
            entry[f"abs_day{h}"] = float(np.mean([abs(i["move"][h]) for i in items]))
        rated = [i for i in items if i["direction"] in ("up", "down")]
        entry["direction_agrees_day1"] = (
            float(np.mean([(i["move"][1] > 0) == (i["direction"] == "up") for i in rated])) if len(rated) >= 10 else None)
        entry["n_rated_direction"] = len(rated)
        out[ev] = entry
    return out


def compute(db: Session, panel: pd.DataFrame, bench: pd.Series) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    seen = 0
    q = db.query(NewsWireItem).filter(NewsWireItem.event_type.isnot(None), NewsWireItem.published_at.isnot(None))
    for item in q.all():
        syms = [s for s in (item.symbols or "").split(",") if s]
        if len(syms) != 1 or item.about_symbols is False or item.published_at is None:
            continue
        seen += 1
        move = reaction(panel, bench, syms[0], item.published_at.date())
        if move is not None and item.event_type:
            rows.append({"event_type": item.event_type, "direction": item.direction, "move": move})
    return {
        "items_with_event_type": seen,
        "items_complete": len(rows),
        "by_event_type": table(rows),
        "reading": (
            "Mean absolute move beyond the benchmark over sessions 0, 1 and 2 after the publication date, per event "
            "type. Closes only: an item after the close shows in day 1. A ranking of alert importance, not a trading "
            f"signal; types under {MIN_ITEMS} items are counts only. Analysis due mid-March 2027."
        ),
    }
