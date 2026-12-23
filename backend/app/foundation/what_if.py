"""What if one market moves hard: today's weights under a shock to one factor (Risk tab, 23 Dec 2026, roadmap L-R2).

The other markets are not held still. Each shock moves the book by its own measured link to that factor on the
days the factor was rough (the most volatile quarter of the past), which is the conditional mean of the book given
the shock; correlations tend to rise in such stretches, so calm days would flatter the result. The link strength
(correlation) is reported, so a weak one is read as weak. No probabilities: these are "if this happens" numbers.

The link is measured on overlapping five-day returns. US factors close at 22:00 Berlin and Xetra holdings at
17:30, so daily returns only partly overlap and would understate a US link by up to half.
"""
from __future__ import annotations

from typing import Any

import numpy as np
from sqlalchemy.orm import Session

from app.foundation.factor_stress import MIN_COMMON, rough_days

#: Days summed on both sides before the link is measured (bridges different closing times).
STEP = 5
#: Rough days needed; they overlap, so this is about 25 separate five-day stretches.
MIN_ROUGH = 125
#: (id, factor symbol, the move asked about). Each symbol is restated in euros, so a dollar factor carries the dollar.
SHOCKS: tuple[tuple[str, str, float], ...] = (
    ("world", "EUNL.DE", -0.20),
    ("us", "SPY", -0.20),
    ("tech", "QQQ", -0.30),
    ("emerging", "IS3N.DE", -0.25),
    ("euro_bonds", "EUNH.DE", -0.10),
    ("gold", "4GLD.DE", -0.20),
)


def conditional_move(book: dict[str, float], factor: dict[str, float], shock: float) -> dict[str, Any] | None:
    """The book's expected move when ``factor`` moves ``shock``, from the factor's rough days; None if too little data."""
    days = sorted(set(book) & set(factor))
    if len(days) < MIN_COMMON:
        return None
    b = np.array([book[d] for d in days])
    f = np.array([factor[d] for d in days])
    rough = rough_days(f)[STEP - 1 :]
    if int(rough.sum()) < MIN_ROUGH:
        return None
    window = np.ones(STEP)
    b, f = np.convolve(b, window, "valid")[rough], np.convolve(f, window, "valid")[rough]
    var = float(np.var(f, ddof=1))
    if var <= 0 or float(np.var(b, ddof=1)) <= 0:
        return None
    beta = float(np.cov(b, f, ddof=1)[0, 1]) / var
    return {"move": round(beta * shock, 4), "link": round(float(np.corrcoef(b, f)[0, 1]), 2), "days": int(len(b))}


def what_if_report(book: dict[str, float], factors: dict[str, dict[str, float]], value_eur: float) -> list[dict[str, Any]]:
    """One row per shock with enough shared history, worst for the book first (pure)."""
    rows = []
    for sid, symbol, shock in SHOCKS:
        hit = conditional_move(book, factors.get(symbol) or {}, shock)
        if hit is None:
            continue
        rows.append({"id": sid, "factor": symbol, "shock": shock, **hit, "change_eur": round(hit["move"] * value_eur, 2)})
    rows.sort(key=lambda r: r["change_eur"])
    return rows


def book_what_if(db: Session, user_id: str) -> dict[str, Any]:
    from app.foundation.tail_risk import _daily_returns, book_return_inputs

    base: dict[str, Any] = {"estimate": True, "not_tax_advice": True, "currency": "EUR"}
    inp = book_return_inputs(db, user_id)
    if not inp["ok"]:
        return {**base, "available": False, "reason": inp["reason"]}
    w, series = inp["weights"], inp["series"]
    wsum = sum(w.values())
    common = sorted(set.intersection(*(set(series[k]) for k in w)))
    book = {d: float(sum(w[k] / wsum * series[k][d] for k in w)) for d in common}
    factors = {symbol: _daily_returns(db, symbol, 3650) for _, symbol, _ in SHOCKS}
    rows = what_if_report(book, factors, inp["total"])
    if not rows:
        return {**base, "available": False, "reason": "Not enough price history."}
    return {**base, "available": True, "value_eur": round(inp["total"], 2), "rows": rows}
