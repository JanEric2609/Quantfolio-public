"""One list of every paper book (roadmap C1, slice 1: the read side).

The Paper books page used to build its cards in the browser from six endpoints, so two surfaces could quietly show
different numbers for the same book. Here the cards come from one place, and each number is read from the same
function the book's own page reads (``get_summary``, ``ladder_state``, ``desk_status``, ``algo.overview``), which
``tests/test_books_api.py`` pins: same book, same number on every surface. Read-only; no book is created or changed.

A book that lives in one deployment only registers itself with :func:`register_book_source` (``order`` places it
in the list), so this module never imports it.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any, NamedTuple

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.foundation.lang import num, tr
from app.decision.desk import desk_status, scorecard
from app.decision.graduation import ladder_state
from app.decision.paper_portfolio import get_or_create_paper_portfolio, get_summary
from app.foundation.auth import current_user
from app.foundation.core.db import get_db
from app.foundation.models.entities import User
from app.interface.api import algo as algo_api
from app.interface.api import llm_portfolio as llm_portfolio_api

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/books", tags=["books"])

BookSource = Callable[[Session, User], dict[str, Any] | None]


class _Source(NamedTuple):
    order: int
    key: str
    title: str
    to: str
    read: BookSource
    admin_only: bool = False


_EXTRA: list[_Source] = []


def book(key: str, title: str, to: str, tone: str, status: str, *, stat: dict[str, Any] | None = None,
         line: str | None = None, data: dict[str, Any] | None = None) -> dict[str, Any]:
    """The one card shape: a status word, at most one number, one line, one link. ``data`` holds the raw figures."""
    return {"key": key, "title": title, "to": to, "tone": tone, "status": status, "available": True,
            "stat": stat, "line": line, "data": data or {}}


def unavailable(key: str, title: str, to: str) -> dict[str, Any]:
    return {**book(key, title, to, "off", "Unavailable", line="Could not be loaded right now."), "available": False}


def register_book_source(order: int, key: str, title: str, to: str):
    """Decorator: add a book that exists in this deployment only. A failing source shows as "Unavailable"."""
    def deco(fn: BookSource) -> BookSource:
        _EXTRA.append(_Source(order, key, title, to, fn))
        return fn
    return deco


def _paper(db: Session, user: User) -> dict[str, Any]:
    portfolio, _ = get_or_create_paper_portfolio(db, user.id)
    s = get_summary(db, portfolio.id)
    bench = s.get("benchmark") or {}
    excess = bench.get("excess_return_pct") if bench.get("available") else None
    return book(
        "paper", tr("Paper portfolio", "Musterdepot"), "/paper/portfolio", "good", tr("Running", "Läuft"),
        stat={"label": tr("Since start", "Seit Start"), "kind": "percent_delta", "value": s["total_return_pct"]},
        line=(tr(f"{s['total_value']:,.0f} {s['currency']}, {'ahead of' if excess >= 0 else 'behind'} MSCI World by "
                 f"{abs(excess) * 100:.1f} pts",
                 f"{num(s['total_value'], ',.0f')} {s['currency']}, {num(abs(excess) * 100, '.1f')} Punkte "
                 f"{'vor' if excess >= 0 else 'hinter'} dem MSCI World") if excess is not None
              else tr(f"{s['total_value']:,.0f} {s['currency']}, {s['holding_count']} holdings",
                      f"{num(s['total_value'], ',.0f')} {s['currency']}, {s['holding_count']} Positionen")),
        data={"total_value": s["total_value"], "currency": s["currency"], "holding_count": s["holding_count"],
              "total_return_pct": s["total_return_pct"], "excess_return_pct": excess},
    )


def _llm(db: Session, user: User) -> dict[str, Any]:
    state = ladder_state(db, user.id)
    llm = next((c for c in state["candidates"] if c.get("slot") == "llm"), None)
    funded = (state.get("funding") or {}).get("slot") == "llm"
    weight = state["satellite_weight_pct"] if funded else 0
    stage = llm["stage"] if llm else 0
    return book(
        "llm", tr("LLM advisor", "LLM-Berater"), "/advisor", "good" if llm and stage > 0 else "watch",
        (llm or {}).get("stage_name") or tr("Collecting evidence", "Sammelt Belege"),
        stat={"label": tr("Real weight earned", "Verdientes echtes Gewicht"), "kind": "percent_points", "value": weight},
        line=tr("Daily paper decisions, scored against MSCI World.", "Tägliche Papierentscheidungen, gemessen am MSCI World."),
        data={"stage": stage, "satellite_weight_pct": state["satellite_weight_pct"], "funded": funded},
    )


def _mandates(db: Session, user: User) -> dict[str, Any]:
    n = len(llm_portfolio_api.list_llm_portfolios(user=user, db=db))
    return book(
        "mandates", tr("Mandates", "Mandate"), "/mandates", "watch" if n else "off",
        tr("Comparing", "Vergleicht") if n else tr("Not started", "Nicht gestartet"),
        stat={"label": tr("Rule sets", "Regelwerke"), "kind": "count", "value": n},
        line=tr("Rule sets side by side on paper. Not advice.", "Regelwerke nebeneinander auf dem Papier. Keine Beratung."),
        data={"rule_sets": n},
    )


def _desk(db: Session, user: User) -> dict[str, Any]:
    status = desk_status(db, user.id)
    cells = len(scorecard(db).get("cells") or {})
    halted = bool(status["halt"].get("halted"))
    use = status["usage_today"]
    return book(
        "desk", tr("Derivatives desk", "Derivate-Desk"), "/desk", "off" if halted else "good",
        tr("Halted", "Angehalten") if halted else tr("Running", "Läuft"),
        stat={"label": tr("Open now", "Derzeit offen"), "kind": "ratio", "value": f"{use['open_live']} / {use['max_open_live']}"},
        line=tr(f"{cells} paper cells collecting evidence.", f"{cells} Papierzellen sammeln Belege."),
        data={"halted": halted, "open_live": use["open_live"], "max_open_live": use["max_open_live"], "cells": cells},
    )


def _algo(_db: Session, user: User) -> dict[str, Any]:
    o = algo_api.overview(user)
    funded = int(o["funded_candidates"])
    return book(
        "algo", tr("Algo (research)", "Algo (Forschung)"), "/algo", "good" if funded > 0 else "watch",
        tr("Funded", "Finanziert") if funded > 0 else tr("Paper only", "Nur auf dem Papier"),
        stat={"label": tr("Paper cells", "Papierzellen"), "kind": "count", "value": len(o["paper_cells"])},
        line=(tr("No rule has earned real money yet.", "Noch keine Regel hat echtes Geld verdient.") if funded == 0
              else tr(f"{funded} rule(s) funded.", f"{funded} Regel(n) finanziert.")),
        data={"funded_candidates": funded, "paper_cells": len(o["paper_cells"])},
    )


_CORE: list[_Source] = [
    _Source(1, "paper", "Paper portfolio", "/paper/portfolio", _paper),
    _Source(2, "llm", "LLM advisor", "/advisor", _llm),
    _Source(3, "mandates", "Mandates", "/mandates", _mandates),
    _Source(4, "desk", "Derivatives desk", "/desk", _desk, admin_only=True),
    _Source(6, "algo", "Algo (research)", "/algo", _algo),
]


def list_books(db: Session, user: User) -> list[dict[str, Any]]:
    sources = [s for s in _CORE if user.role == "admin" or not s.admin_only] + _EXTRA
    rows: list[dict[str, Any]] = []
    for src in sorted(sources, key=lambda s: s.order):
        try:
            row = src.read(db, user)
        except Exception:  # noqa: BLE001 - one book failing must not blank the list
            logger.exception("book %s could not be read", src.key)
            row = None
        rows.append(row or unavailable(src.key, src.title, src.to))
    return rows


@router.get("")
def get_books(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    """Every paper book as the same card; the numbers are the ones each book's own page shows."""
    return {"books": list_books(db, user)}
