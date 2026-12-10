"""Sector and industry medians of the valuation multiples, from the fundamentals the app already stores.

The Fundamental View used to say "no sector comparison is stored". The peers are the other companies in the
``fundamentals`` table (the Discover universe plus everything researched), grouped by the provider's industry
when it has enough names and by sector otherwise. A multiple needs at least ``MIN_PEERS`` other companies with a
positive value; the company itself is left out so it cannot pull its own median.
"""
from __future__ import annotations

import json
import statistics
import time
import weakref
from collections import defaultdict
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.foundation.models.entities import Fundamental
from app.foundation.providers.utils import canonical_symbol

MIN_PEERS = 8
#: A multiple within this band around the median is "in line with" it.
BAND_LOW, BAND_HIGH = 0.8, 1.25
MULTIPLES = ("pe_ratio", "forward_pe", "ev_ebitda", "pb_ratio")
_TTL_S = 6 * 3600

_cache: dict[int, tuple[float, dict[tuple[str, str], dict[str, list[tuple[str, float]]]], weakref.ref]] = {}


@dataclass(frozen=True)
class PeerMedian:
    median: float
    n: int
    group: str  # "industry" | "sector"
    name: str  # e.g. "Household & Personal Products"


def _load(db: Session) -> dict[tuple[str, str], dict[str, list[tuple[str, float]]]]:
    # id() alone can be reused once an engine is freed, so the entry also holds a weak reference to its engine.
    bind = db.get_bind()
    key = id(bind)
    hit = _cache.get(key)
    if hit and hit[2]() is bind and time.monotonic() - hit[0] < _TTL_S:
        return hit[1]
    groups: dict[tuple[str, str], dict[str, list[tuple[str, float]]]] = defaultdict(lambda: defaultdict(list))
    for ticker, raw in db.query(Fundamental.ticker, Fundamental.data_json).all():
        try:
            d = json.loads(raw or "{}")
        except ValueError:
            continue
        for level in ("industry", "sector"):
            name = d.get(level)
            if not isinstance(name, str) or not name.strip():
                continue
            for m in MULTIPLES:
                v = d.get(m)
                if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 < v < 1000:
                    groups[(level, name)][m].append((ticker, float(v)))
    out = {k: dict(v) for k, v in groups.items()}
    _cache[key] = (time.monotonic(), out, weakref.ref(bind))
    return out


def clear_cache() -> None:
    _cache.clear()


def peer_medians(db: Session, ticker: str, sector: str | None, industry: str | None) -> dict[str, PeerMedian]:
    """Median per multiple for the company's industry, falling back to its sector; absent when too few peers."""
    data = _load(db)
    out: dict[str, PeerMedian] = {}
    for m in MULTIPLES:
        for level, name in (("industry", industry), ("sector", sector)):
            if not name:
                continue
            vals = [v for t, v in data.get((level, name), {}).get(m, []) if canonical_symbol(t) != canonical_symbol(ticker)]
            if len(vals) >= MIN_PEERS:
                out[m] = PeerMedian(round(statistics.median(vals), 1), len(vals), level, name)
                break
    return out


def versus(value: float, peer: PeerMedian) -> str:
    """"above", "in line" or "below" the median; the code, not the model, judges."""
    ratio = value / peer.median
    return "above" if ratio > BAND_HIGH else "below" if ratio < BAND_LOW else "in line"
