"""Concentration lens on the real book (roadmap R8, 21 Dec 2026).

How much of the book rides on one holding, one country or one sector, and what a fall in the biggest of each would
cost in euros. Rounded, labelled shocks on purpose: the point is the exposure, not a forecast. A fund is itself
diversified, so a big fall in a single *fund* is a market stress, not a one-company event; the text says which.
"""
from __future__ import annotations

from typing import Any

HOLDING_SHOCK = -0.50
GROUP_SHOCK = -0.30
_SKIP = {"Other", "Unclassified", "unclassified"}


def _top_group(view: dict[str, Any] | None) -> dict[str, Any] | None:
    rows = [r for r in ((view or {}).get("rows") or []) if r.get("name") not in _SKIP and float(r.get("weight") or 0) > 0]
    return max(rows, key=lambda r: float(r["weight"])) if rows else None


def concentration_from(
    holdings: list[tuple[str, bool, float]], value: float, country_view: dict[str, Any] | None, sector_view: dict[str, Any] | None,
) -> dict[str, Any]:
    """``holdings`` is ``(name, is_fund, euro value)`` per position; ``value`` the securities total in euros (pure)."""
    ranked = sorted((h for h in holdings if h[2] > 0), key=lambda h: -h[2])
    total = sum(h[2] for h in ranked)
    if not ranked or total <= 0 or value <= 0:
        return {"available": False}
    weights = [h[2] / total for h in ranked]
    top_name, top_is_fund, top_value = ranked[0]
    shocks = [{
        "id": "largest_holding",
        "label": f"Largest holding ({top_name}) falls {abs(HOLDING_SHOCK):.0%}",
        "weight": round(weights[0], 4), "shock": HOLDING_SHOCK, "loss_eur": round(-HOLDING_SHOCK * top_value, 2),
        "is_fund": top_is_fund, "kind": "holding", "name": top_name,
    }]
    for sid, kind, view in (("largest_country", "country", country_view), ("largest_sector", "sector", sector_view)):
        row = _top_group(view)
        if row is not None:
            w = float(row["weight"])
            shocks.append({"id": sid, "label": f"Largest {kind} ({row['name']}) falls {abs(GROUP_SHOCK):.0%}", "weight": round(w, 4),
                           "shock": GROUP_SHOCK, "loss_eur": round(-GROUP_SHOCK * w * value, 2), "is_fund": None,
                           "kind": kind, "name": row["name"]})
    return {
        "available": True, "holdings": len(ranked), "top1_weight": round(weights[0], 4),
        "top3_weight": round(sum(weights[:3]), 4), "effective_holdings": round(1 / sum(w * w for w in weights), 2),
        "largest_is_fund": top_is_fund, "shocks": shocks,
        "note": "Rounded, labelled shocks to show the exposure. A fund holds many companies, so a fall in one fund is a market "
                "fall, not a one-company event. Country and sector weights look through funds where we know their index.",
    }


def book_concentration(db: Any, user_id: str, xray: dict[str, Any]) -> dict[str, Any]:
    """Gather the positions and call :func:`concentration_from` with the X-ray's country and sector views."""
    from app.foundation.live_positions import asset_type_for, combined_positions

    holdings: list[tuple[str, bool, float]] = []
    for p in combined_positions(db, user_id, include_unreconciled=True):
        if p.value <= 0 or asset_type_for(p.security_type) == "derivative":
            continue
        kind = asset_type_for(p.security_type)
        holdings.append((p.name or p.ticker or p.isin, kind in ("etf", "fund"), float(p.value)))
    return concentration_from(holdings, float(xray.get("securities_value") or 0), xray.get("country_view"), xray.get("sector_view"))
