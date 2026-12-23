"""One value curve per paper portfolio next to the same start in MSCI World (roadmap D1, Paper books page).

Every managed paper portfolio (the manual one, the advisor sleeves, the LLM mandates) gets the same read: its daily
value and the benchmark's, both indexed to 100 at the start of the current run, the gap in points, the days it has
run and a plain word. The word is not evidence: below ``MIN_DAYS`` it says "too early", above it only says ahead or
behind. Whether a book has earned anything is decided by the ladder and the e-processes on the Evidence page.
"""
from __future__ import annotations

from bisect import bisect_right
from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from app.decision.paper_portfolio import RETIRED, get_snapshots, inception_date, passive_benchmark
from app.foundation.comparators import comparator_indexes
from app.foundation.models.entities import PaperPortfolio

MIN_DAYS = 30
MAX_POINTS = 90
MAX_CARRY_DAYS = 5


def _thin(points: list[dict[str, Any]], limit: int = MAX_POINTS) -> list[dict[str, Any]]:
    if len(points) <= limit:
        return points
    step = (len(points) - 1) / (limit - 1)
    return [points[round(i * step)] for i in range(limit)]


def book_curve(db: Session, portfolio: PaperPortfolio) -> dict[str, Any]:
    baseline = float(portfolio.baseline_value or 0)
    snaps = get_snapshots(db, portfolio.id, days=3650) if baseline > 0 else []
    start = inception_date(portfolio)
    bench: dict[str, Any] = dict(passive_benchmark(db, portfolio, baseline, series=True)) if baseline > 0 else {}
    bench_series: dict[str, float] = bench.get("series") or {} if bench.get("available") else {}
    # Snapshots exist for every calendar day, closes only for trading days: carry the last close forward.
    closes = sorted((date.fromisoformat(k), float(v)) for k, v in bench_series.items())
    close_days = [d for d, _ in closes]

    def _carried(day: date) -> float | None:
        i = bisect_right(close_days, day) - 1
        if i < 0 or (day - close_days[i]).days > MAX_CARRY_DAYS:
            return None
        return closes[i][1]

    points = []
    for s in snaps:
        if s.date < start:
            continue
        carried = _carried(s.date)
        points.append({"date": s.date.isoformat(), "book": round(float(s.total_value) / baseline * 100.0, 2),
                       "benchmark": round(carried / baseline * 100.0, 2) if carried is not None else None})
    simple = comparator_indexes(db, [start.isoformat(), *(p["date"] for p in points)])
    for i, point in enumerate(points, start=1):
        point["mix"], point["calm_mix"] = simple["ucits_mix"][i], simple["calm_mix"][i]
    last = points[-1] if points else None
    days = (snaps[-1].date - start).days if snaps and snaps[-1].date >= start else 0
    excess = round(last["book"] - last["benchmark"], 2) if last and last["benchmark"] is not None else None
    if excess is None:
        word = "No benchmark" if not closes else "Too early"
    elif days < MIN_DAYS:
        word = "Too early"
    else:
        word = "Ahead of MSCI World" if excess >= 0 else "Behind MSCI World"
    return {
        "id": portfolio.id, "name": portfolio.name, "mandate": portfolio.mandate, "managed_by": portfolio.managed_by,
        "start": start.isoformat(), "days": days, "book_index": last["book"] if last else None,
        "benchmark_index": last["benchmark"] if last else None,
        "mix_index": last["mix"] if last else None, "calm_mix_index": last["calm_mix"] if last else None, "excess_pts": excess, "word": word,
        "series": _thin(points),
    }


def books_overview(db: Session, user_id: str) -> dict[str, Any]:
    portfolios = db.query(PaperPortfolio).filter(PaperPortfolio.user_id == user_id).order_by(PaperPortfolio.created_at).all()
    # A retired sleeve (a replaced challenger, the old shared sleeve) is frozen and kept only in
    # ``paper_portfolio_archives``; listing it next to the live books read as a duplicate.
    live = [p for p in portfolios if p.managed_by != RETIRED]
    return {
        "estimate": True, "min_days": MIN_DAYS, "books": [book_curve(db, p) for p in live],
        "retired_hidden": len(portfolios) - len(live),
    }
