"""The weekly spotlight: one page of what the app already knows, read together (roadmap, 18 Dec 2026).

Four short blocks, every figure read from the function the screen of that block already reads, nothing computed
twice and nothing new stored: the market (regime and the ECB stress index), Discover's open calls with its track
record next to them, the book's X-ray headline, and (context only) the calendar and positioning lines. It is
information for the owner. Nothing acts on it: no alert, no order, no weight in any plan reads this page, and each
block says so where a reader could take it for a signal. A block that cannot be read says why and is left out.
"""
from __future__ import annotations

import logging
import time
from datetime import UTC, datetime
from threading import Lock
from typing import Any

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

FOOTER = "Model-generated, for information only. Nothing in this page places an order or changes a plan."
TOP_CALLS = 3
#: The calendar and positioning lines do not depend on the user and change at most daily: one read per 12 hours
#: (the first one can fetch decades of index history, so it is not repeated on every page view).
CONTEXT_SECONDS = 12 * 3600
_context_cache: tuple[float, dict[str, Any]] | None = None
_context_lock = Lock()


def _market(db: Session) -> dict[str, Any]:
    from app.foundation import ciss
    from app.lab.regime import get_or_refresh_regime

    regime = get_or_refresh_regime(db)
    stress = ciss.current_reading()
    return {
        "available": bool(regime.get("available")) or bool(stress.get("available")),
        "regime": regime.get("label") if regime.get("available") else None,
        "regime_since": regime.get("state_since"),
        "vix": regime.get("vix"),
        "stress_level": stress.get("level") if stress.get("available") else None,
        "stress_percentile": stress.get("percentile") if stress.get("available") else None,
        "stress_as_of": stress.get("as_of") if stress.get("available") else None,
    }


def _discover(db: Session, user_id: str) -> dict[str, Any]:
    from app.decision.discover.skill_snapshot import skill_summary

    s = skill_summary(db, user_id)
    calls = list(s.get("open_calls") or [])
    moved = [c for c in calls if c.get("move") is not None]
    top = sorted((c for c in calls if c.get("conviction") is not None), key=lambda c: -float(c["conviction"]))
    return {
        "available": True,
        "open_calls": s["pending"],
        "up_since_call": sum(1 for c in moved if c["move"] > 0),
        "down_since_call": sum(1 for c in moved if c["move"] < 0),
        "top_calls": [
            {"symbol": c["symbol"], "conviction": c["conviction"], "move": c.get("move"),
             "resolve_at": c.get("resolve_at")}
            for c in top[:TOP_CALLS]
        ],
        "track_record": {
            "benchmark": s["benchmark"],
            "resolved": s["resolved"],
            "hit_rate": s["hit_rate"],
            "mean_excess_return": s["mean_excess_return"],
            "independent_windows": s["independent_windows"],
            "min_independent_windows": s["min_independent_windows"],
            "next_resolve_at": s["next_resolve_at"],
            "enough": s["independent_windows"] >= s["min_independent_windows"],
        },
    }


def _book(db: Session, user_id: str) -> dict[str, Any]:
    from app.foundation.xray import UNCLASSIFIED, book_xray

    x = book_xray(db, user_id)
    if not x.get("available"):
        return {"available": False}

    def lead(view: dict[str, Any] | None) -> dict[str, Any] | None:
        rows = [r for r in (view or {}).get("rows", []) if r["name"] not in ("Other", UNCLASSIFIED)]
        return {"name": rows[0]["name"], "weight": rows[0]["weight"]} if rows else None

    return {"available": True, "positions": x.get("positions"), "top_currency": lead(x.get("currency_view")),
            "top_country": lead(x.get("country_view")), "top_sector": lead(x.get("sector_view"))}


def _context(db: Session) -> dict[str, Any]:
    """Context only: how often this calendar month rose in each index, and where speculators stand in euro and gold."""
    global _context_cache
    with _context_lock:
        if _context_cache is not None and time.monotonic() - _context_cache[0] < CONTEXT_SECONDS:
            return _context_cache[1]
    from app.foundation import cot, seasonality

    out = {"available": True, "month": datetime.now(UTC).month,
           "seasonality": seasonality.current_month_lines(db), "positioning": cot.current_readings()}
    out["available"] = bool(out["seasonality"] or out["positioning"])
    if out["available"]:  # an empty read (a feed down) is retried on the next view
        with _context_lock:
            _context_cache = (time.monotonic(), out)
    return out


def reset_context_cache() -> None:
    global _context_cache
    with _context_lock:
        _context_cache = None


def build(db: Session, user_id: str) -> dict[str, Any]:
    """The spotlight. Each block is read on its own; a failure drops only that block."""
    blocks: dict[str, Any] = {}
    for name, read in (("market", lambda: _market(db)), ("discover", lambda: _discover(db, user_id)),
                       ("book", lambda: _book(db, user_id)), ("context", lambda: _context(db))):
        try:
            blocks[name] = read()
        except (SQLAlchemyError, ValueError, KeyError, TypeError, OSError, RuntimeError) as exc:
            logger.warning("weekly spotlight: %s unavailable: %s", name, type(exc).__name__)
            blocks[name] = {"available": False}
    return {"generated_at": datetime.now(UTC).isoformat(), "context_only": True, "footer": FOOTER, **blocks}
