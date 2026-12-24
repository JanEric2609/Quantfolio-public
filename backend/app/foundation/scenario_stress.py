"""Scenario stress on the real book (roadmap B7): what a known bad market would cost, in euros.

Deliberately simple and labelled as such: one market shock applied to the value of the securities (funds and stocks;
a warrant is excluded), the US-dollar leg of a euro move from the X-ray's currency view, and one reverse stress: the fall
that takes the book back to the money in since tracking began (its first snapshot's value plus later deposits). Named episodes are measured peak-to-trough falls of the benchmark in euros (``stress_episodes``), with the old rounded
figure as a labelled fallback where history does not reach back; the page says which is which. Nothing here forecasts.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

#: The one scenario that is not a named episode, so it is never measured: an ordinary bad year.
MILD_SCENARIO: dict[str, Any] = {"id": "mild", "label": "An ordinary bad year", "shock": -0.15, "rounded_shock": -0.15,
                                 "source": "rounded", "series": None, "peak": None, "trough": None}
#: A stronger or weaker euro against the dollar, applied only to the dollar share of the book.
FX_MOVE = 0.10


def _usd_share(xray: dict[str, Any]) -> float:
    view = xray.get("currency_view") or {}
    for row in view.get("rows", []):
        if row.get("name") == "USD":
            return float(row["weight"])
    return 0.0


#: Round falls for the loss ladder (reverse stress, R6): what each would cost in euros.
LADDER = (0.10, 0.20, 0.30, 0.40, 0.50)
#: A saving rate needs at least this long a record before it is quoted.
MIN_SAVING_DAYS = 90


def stress_from(
    value: float, usd_share: float, contributions: float | None, episodes: list[dict[str, Any]] | None = None,
    saving_per_year: float | None = None,
) -> dict[str, Any]:
    """The stress table for a book worth *value* euros (pure; the rest of this module only gathers inputs).

    ``episodes`` are rows from :func:`app.foundation.stress_episodes.measured_episodes`; without them only the
    rounded figures are used (``source: "rounded"``).
    """
    if episodes is None:
        from app.foundation.stress_episodes import EPISODES

        episodes = [{"id": e.id, "label": e.label, "shock": e.rounded, "rounded_shock": e.rounded, "source": "rounded",
                     "series": None, "peak": None, "trough": None} for e in EPISODES if e.rounded is not None]
    scenarios = [
        {**ep, "loss_eur": round(-ep["shock"] * value, 2), "value_after_eur": round(value * (1 + ep["shock"]), 2)}
        for ep in [*episodes, MILD_SCENARIO]
    ]
    # EUR up 10 % cuts a dollar asset by 1 - 1/1.1; EUR down 10 % lifts it by 1/0.9 - 1.
    fx = [
        {"id": "eur_up", "label": "Euro 10 % stronger against the dollar", "change_eur": round(value * usd_share * (1 / (1 + FX_MOVE) - 1), 2)},
        {"id": "eur_down", "label": "Euro 10 % weaker against the dollar", "change_eur": round(value * usd_share * (1 / (1 - FX_MOVE) - 1), 2)},
    ]
    reverse = None
    ladder = [{"fall": f, "loss_eur": round(f * value, 2)} for f in LADDER] if value > 0 else []
    # The fall that costs as much as a year of saving: a stress in the owner's own unit (how many years of deposits).
    year_fall = round(saving_per_year / value, 4) if saving_per_year and saving_per_year > 0 and value > 0 else None
    if contributions is not None and contributions > 0 and value > 0:
        gain = value - contributions
        reverse = {
            "contributions_eur": round(contributions, 2),
            "fall_to_money_in": round(max(0.0, gain) / value, 4),
            "already_below": gain < 0,
        }
    return {"value_eur": round(value, 2), "usd_share": round(usd_share, 4), "scenarios": scenarios, "fx": fx, "reverse": reverse,
            "ladder": ladder, "saving_per_year_eur": round(saving_per_year, 2) if saving_per_year else None,
            "fall_equal_to_a_year_of_saving": year_fall}


def book_stress(db: Session, user_id: str) -> dict[str, Any]:
    from app.foundation.book_performance import compute_book_performance
    from app.foundation.xray import book_xray

    xray = book_xray(db, user_id)
    base: dict[str, Any] = {"estimate": True, "not_tax_advice": True, "currency": "EUR"}
    if not xray.get("available"):
        return {**base, "available": False, "reason": "No securities yet."}
    perf = compute_book_performance(db, user_id)
    # Money in since tracking began: the first snapshot's value (what the book already held) plus every later flow.
    # The record holds only what a bank or broker reports: with holdings typed in by hand it is not this book's.
    recorded = bool(perf.get("available")) and not xray.get("by_hand_value")
    contributions = (
        float(perf.get("value_start_eur") or 0.0) + float(perf.get("net_contributions_eur") or 0.0) if recorded else None
    )
    from app.foundation.stress_episodes import measured_episodes

    span = int(perf.get("days") or 0) if recorded else 0
    saving = float(perf.get("net_contributions_eur") or 0.0) / span * 365.0 if span >= MIN_SAVING_DAYS else None
    out = stress_from(float(xray["securities_value"]), _usd_share(xray), contributions, measured_episodes(db), saving)
    from app.foundation.concentration_stress import book_concentration

    return {
        **base, "available": True, **out, "concentration": book_concentration(db, user_id, xray),
        "note": "Measured peak-to-trough falls of a broad stock index (where our price history reaches back; otherwise a rounded figure, marked) applied to the whole book. Not a forecast; bonds, gold and hedges are not modelled.",
    }
