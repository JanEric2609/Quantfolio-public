"""Scenario stress on the real book (roadmap B7): what a known bad market would cost, in euros.

Deliberately simple and labelled as such: one market shock applied to the value of the securities (funds and stocks;
a warrant is excluded), the US-dollar leg of a euro move from the X-ray's currency view, and one reverse stress: the fall
that takes the book back to the money in since tracking began (its first snapshot's value plus later deposits). The shocks are rounded, hand-set peak-to-trough moves of a broad world stock
index, not a model; the page says so. Nothing here forecasts.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

#: (id, label, market shock). Rounded peak-to-trough moves of a broad world stock index, in euros.
MARKET_SCENARIOS: tuple[tuple[str, str, float], ...] = (
    ("gfc_2008", "2008 financial crisis", -0.50),
    ("covid_2020", "Covid crash, Feb to Mar 2020", -0.34),
    ("rates_2022", "2022 rate shock", -0.25),
    ("mild", "An ordinary bad year", -0.15),
)
#: A stronger or weaker euro against the dollar, applied only to the dollar share of the book.
FX_MOVE = 0.10


def _usd_share(xray: dict[str, Any]) -> float:
    view = xray.get("currency_view") or {}
    for row in view.get("rows", []):
        if row.get("name") == "USD":
            return float(row["weight"])
    return 0.0


def stress_from(value: float, usd_share: float, contributions: float | None) -> dict[str, Any]:
    """The stress table for a book worth *value* euros (pure; the rest of this module only gathers inputs)."""
    scenarios = [
        {"id": sid, "label": label, "shock": shock, "loss_eur": round(-shock * value, 2), "value_after_eur": round(value * (1 + shock), 2)}
        for sid, label, shock in MARKET_SCENARIOS
    ]
    # EUR up 10 % cuts a dollar asset by 1 - 1/1.1; EUR down 10 % lifts it by 1/0.9 - 1.
    fx = [
        {"id": "eur_up", "label": "Euro 10 % stronger against the dollar", "change_eur": round(value * usd_share * (1 / (1 + FX_MOVE) - 1), 2)},
        {"id": "eur_down", "label": "Euro 10 % weaker against the dollar", "change_eur": round(value * usd_share * (1 / (1 - FX_MOVE) - 1), 2)},
    ]
    reverse = None
    if contributions is not None and contributions > 0 and value > 0:
        gain = value - contributions
        reverse = {
            "contributions_eur": round(contributions, 2),
            "fall_to_money_in": round(max(0.0, gain) / value, 4),
            "already_below": gain < 0,
        }
    return {"value_eur": round(value, 2), "usd_share": round(usd_share, 4), "scenarios": scenarios, "fx": fx, "reverse": reverse}


def book_stress(db: Session, user_id: str) -> dict[str, Any]:
    from app.foundation.book_performance import compute_book_performance
    from app.foundation.xray import book_xray

    xray = book_xray(db, user_id)
    base: dict[str, Any] = {"estimate": True, "not_tax_advice": True, "currency": "EUR"}
    if not xray.get("available"):
        return {**base, "available": False, "reason": "No synced positions yet."}
    perf = compute_book_performance(db, user_id)
    # Money in since tracking began: the first snapshot's value (what the book already held) plus every later flow.
    contributions = (
        float(perf.get("value_start_eur") or 0.0) + float(perf.get("net_contributions_eur") or 0.0)
        if perf.get("available") else None
    )
    out = stress_from(float(xray["securities_value"]), _usd_share(xray), contributions)
    return {
        **base, "available": True, **out,
        "note": "Rounded peak-to-trough moves of a broad world stock index applied to the whole book. Not a forecast; bonds, gold and hedges are not modelled.",
    }
