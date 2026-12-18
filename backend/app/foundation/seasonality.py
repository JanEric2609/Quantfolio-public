"""Calendar-month seasonality of an index: how often a month closed up, and its median return.

Context only. A month that was up in 70 % of the last 30 years is a description of the past, not a forecast, and
with one number per year the sample is small: the line always says how many years it rests on, and shows nothing
below :data:`MIN_YEARS`. Nothing in the app reads it back.
"""
from __future__ import annotations

import logging
import statistics
from collections.abc import Iterable
from datetime import date
from typing import Any

from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

MIN_YEARS = 10
HISTORY_DAYS = 11_000  # about 30 years
#: (label, tickers tried in order). The MSCI World index has the longest history; the ETF is the fallback.
INDICES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("MSCI World", ("^990100-USD-STRD", "EUNL.DE")),
    ("S&P 500", ("^GSPC", "SPY")),
)


def month_end_closes(points: Iterable[tuple[date, float]]) -> dict[tuple[int, int], float]:
    """``{(year, month): last close of that month}``."""
    last: dict[tuple[int, int], tuple[date, float]] = {}
    for day, close in points:
        if close is None or close <= 0:
            continue
        key = (day.year, day.month)
        if key not in last or day > last[key][0]:
            last[key] = (day, float(close))
    return {k: v[1] for k, v in last.items()}


def month_stats(points: Iterable[tuple[date, float]], month: int, today: date) -> dict[str, Any] | None:
    """Return of calendar *month* in each full year: ``years``, ``up_years``, ``up_share`` and ``median``.

    The month still running at *today* is left out. ``None`` below :data:`MIN_YEARS` years.
    """
    ends = month_end_closes(points)
    returns: list[float] = []
    for (year, m), close in sorted(ends.items()):
        if m != month or (year, m) >= (today.year, today.month):
            continue
        prev = ends.get((year - 1, 12) if m == 1 else (year, m - 1))
        if prev:
            returns.append(close / prev - 1.0)
    if len(returns) < MIN_YEARS:
        return None
    ups = sum(1 for r in returns if r > 0)
    return {"month": month, "years": len(returns), "up_years": ups, "up_share": ups / len(returns),
            "median": statistics.median(returns)}


def _points(db: Session, ticker: str) -> list[tuple[date, float]]:
    from app.foundation import market

    out: list[tuple[date, float]] = []
    for row in market.history(db, ticker, days=HISTORY_DAYS):
        day, close = row.get("date"), row.get("close")
        if isinstance(day, date) and close:
            out.append((day, float(close)))
    return out


def current_month_lines(db: Session, today: date | None = None) -> list[dict[str, Any]]:
    """One entry per index that has enough history: ``{index, ticker, month, years, up_years, up_share, median}``."""
    today = today or date.today()
    out: list[dict[str, Any]] = []
    for label, tickers in INDICES:
        for ticker in tickers:
            try:
                stats = month_stats(_points(db, ticker), today.month, today)
            except (OSError, RuntimeError, ValueError, KeyError, TypeError) as exc:
                logger.info("seasonality: %s unavailable: %s", ticker, type(exc).__name__)
                continue
            if stats is not None:
                out.append({"index": label, "ticker": ticker, **stats})
                break
    return out
