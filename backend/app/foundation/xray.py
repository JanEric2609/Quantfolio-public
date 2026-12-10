"""X-ray of the real book: what the securities are exposed to once funds are opened up (roadmap F1).

Three views of the same securities, each summing to 1 with an explicit "Not classified" share:

* **Currency**: the index look-through of a mapped fund (``etf_currency``), the hedge currency of a hedged class, else
  the listing currency.
* **Country**: the country weights of the index a mapped fund tracks; a direct stock by its own country.
* **Sector**: the GICS sector weights of the index (``IndexUniverseMember``, today MSCI World from the SPDR file), else the
  sector weights stored from the holdings file of each tracked index (ACWI, EM, Europe ...); a direct stock by its own
  sector. A fund on an index with neither stays "Not classified": no sector is guessed.

Weights are shares of the securities' value (cash is not a security). ``covered`` is the classified share, so a book that
is mostly unmapped says so instead of looking diversified. Reads positions only through ``live_positions``.
"""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.foundation.asset_lookup import find_asset
from app.foundation.data_backbone.listing_currency import resolve_currency
from app.foundation.etf_currency import (
    _HEDGED,
    PROXY_INDEX,
    _index_map,
    etf_country_weights,
    holding_currency_exposure,
)
from app.foundation.live_positions import asset_type_for, combined_positions
from app.foundation.models.entities import IndexCurrencyWeights, IndexUniverseMember

UNCLASSIFIED = "Not classified"
TOP = 12


def index_sector_weights(db: Session, index_key: str) -> dict[str, float] | None:
    """Sector weights (summing to 1) of an index: from its stored members, else from its stored holdings-file weights, else None."""
    key = PROXY_INDEX.get(index_key, index_key)
    rows = db.query(IndexUniverseMember.sector, IndexUniverseMember.weight).filter(IndexUniverseMember.index_key == key).all()
    sums: dict[str, float] = defaultdict(float)
    for sector, weight in rows:
        if sector and weight:
            sums[sector] += float(weight)
    total = sum(sums.values())
    if total > 0:
        return {k: v / total for k, v in sums.items()}
    # No stored members: the sector weights the holdings-file refresh keeps for every tracked index (ACWI, EM, Europe ...).
    row = db.get(IndexCurrencyWeights, key)
    stored = row.sector_weights_json if row is not None else None
    total = sum(stored.values()) if stored else 0.0
    return {k: float(v) / total for k, v in stored.items()} if stored and total > 0 else None


def _member(db: Session, isin: str) -> IndexUniverseMember | None:
    return db.query(IndexUniverseMember).filter(IndexUniverseMember.isin == isin).first()


def _table(acc: dict[str, float], total: float) -> dict[str, Any]:
    known = {k: v for k, v in acc.items() if k != UNCLASSIFIED and v > 0}
    covered = sum(known.values()) / total if total > 0 else 0.0
    ranked = sorted(known.items(), key=lambda kv: -kv[1])
    rows = [{"name": k, "weight": round(v / total, 4)} for k, v in ranked[:TOP]]
    rest = sum(v for _, v in ranked[TOP:])
    if rest > 0:
        rows.append({"name": "Other", "weight": round(rest / total, 4)})
    if covered < 0.9995:
        rows.append({"name": UNCLASSIFIED, "weight": round(1 - covered, 4)})
    return {"rows": rows, "covered": round(covered, 4)}


def book_xray(db: Session, user_id: str) -> dict[str, Any]:
    positions = [p for p in combined_positions(db, user_id, include_unreconciled=True) if p.value > 0]
    total = float(sum((p.value for p in positions), Decimal(0)))
    out: dict[str, Any] = {
        "available": total > 0, "currency": "EUR", "securities_value": round(total, 2),
        "estimate": True, "not_tax_advice": True,
    }
    if total <= 0:
        return {**out, "currency_view": None, "country_view": None, "sector_view": None, "positions": 0}

    index_of = _index_map(db)
    cur: dict[str, float] = defaultdict(float)
    ctry: dict[str, float] = defaultdict(float)
    sect: dict[str, float] = defaultdict(float)
    for p in positions:
        v = float(p.value)
        target = index_of.get(p.isin.upper()) if p.isin else None
        asset = find_asset(db, isin=p.isin, symbol=p.ticker, symbol_fallback=False) if p.isin else None
        kind = asset_type_for(p.security_type) or (asset.asset_type if asset else None)
        if kind == "derivative":
            # A warrant is not long stock exposure (ADR 0026): its value stays unclassified in every view.
            cur[UNCLASSIFIED] += v
            ctry[UNCLASSIFIED] += v
            sect[UNCLASSIFIED] += v
            continue
        is_fund = target is not None or kind in ("etf", "fund")
        listing = resolve_currency(db, p.ticker) if p.ticker else "EUR"
        exposure = holding_currency_exposure(
            db, isin=p.isin, asset_type="etf" if is_fund else "stock", listing_currency=listing)
        for c, w in exposure.weights.items():
            cur[c] += v * w
        if is_fund:
            countries = etf_country_weights(db, p.isin)
            if countries is not None:
                for c, w in countries.weights.items():
                    ctry[c] += v * w
            else:
                ctry[UNCLASSIFIED] += v
            sectors = index_sector_weights(db, target) if target and not target.startswith(_HEDGED) else None
            if sectors is not None:
                for s, w in sectors.items():
                    sect[s] += v * w
            else:
                sect[UNCLASSIFIED] += v
        else:
            member = _member(db, p.isin) if p.isin else None
            country = (member.country if member else None) or (asset.country if asset else None)
            sector = (member.sector if member else None) or (asset.sector if asset else None)
            ctry[country or UNCLASSIFIED] += v
            sect[sector or UNCLASSIFIED] += v
    return {
        **out,
        "positions": len(positions),
        "currency_view": _table(cur, total),
        "country_view": _table(ctry, total),
        "sector_view": _table(sect, total),
    }
