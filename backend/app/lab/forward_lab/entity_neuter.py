"""Entity-neutered headlines and the paired comparison against the original rating (roadmap A7 / N5).

A language model that has read the company's later history can "predict" a headline's price move from memory. The
overnight tone signal already masks names (``news_tone``); the wire rating (``decision/desk/newswire``) does not,
because the owner's alert needs the name. This module masks the ticker and the company's name phrase in a stored
headline so the same model can rate it a second time, blind to who it is about, and compares both ratings with the
move that followed (``news_reaction.reaction``). If the named rating agrees with the price clearly more often than
the neutered one, the difference is memory, not reading. Pure functions; the model calls live in
``scripts/headline_neuter_rescore.py``. Record only: nothing here is stored or used by the desk.
"""
from __future__ import annotations

import re
from math import comb
from typing import Any

MASK = "the company"


def neuter(headline: str, symbols: list[str], phrases: list[str]) -> str:
    """The headline with each ticker and company-name phrase replaced by "the company"; other text is kept."""
    out = headline
    for phrase in sorted({p.strip() for p in phrases if p and len(p.strip()) >= 3}, key=len, reverse=True):
        out = re.sub(rf"(?<!\w){re.escape(phrase)}(?:'s)?(?!\w)", MASK, out, flags=re.IGNORECASE)
    for sym in sorted({s.strip() for s in symbols if s and s.strip()}, key=len, reverse=True):
        # a ticker is masked only as its own token, in capitals or after "$" or inside brackets such as (NASDAQ: AAPL)
        out = re.sub(rf"(?<![A-Za-z0-9])\$?{re.escape(sym.upper())}(?![A-Za-z0-9])", MASK, out)
    return re.sub(rf"(?:{MASK}\s*){{2,}}", MASK + " ", out).strip()


def binomial_p_two_sided(hits: int, n: int) -> float | None:
    """Exact two-sided p of *hits* out of *n* if each were a fair coin; None when there is nothing to test."""
    if n <= 0:
        return None
    tail = sum(comb(n, k) for k in range(0, min(hits, n - hits) + 1)) / 2**n
    return min(1.0, 2 * tail)


def compare(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Each row: ``move`` (day-1 excess move), ``named`` and ``neutered`` (up | down | unclear | None).

    Only rows where both ratings are up or down count. Reports how often each rating had the sign of the move, an
    exact coin-flip p for each, and how often the two ratings disagreed (the pairs that carry the comparison).
    """
    both = [r for r in rows if r.get("named") in ("up", "down") and r.get("neutered") in ("up", "down") and r.get("move") is not None]
    n = len(both)
    named_hits = sum((r["move"] > 0) == (r["named"] == "up") for r in both)
    blind_hits = sum((r["move"] > 0) == (r["neutered"] == "up") for r in both)
    disagree = [r for r in both if r["named"] != r["neutered"]]
    named_only = sum((r["move"] > 0) == (r["named"] == "up") for r in disagree)
    return {
        "estimate": True, "n": n,
        "named_hit_rate": named_hits / n if n else None, "named_p_coin": binomial_p_two_sided(named_hits, n),
        "neutered_hit_rate": blind_hits / n if n else None, "neutered_p_coin": binomial_p_two_sided(blind_hits, n),
        "disagreements": len(disagree), "named_right_when_they_disagree": named_only,
        "disagreement_p": binomial_p_two_sided(named_only, len(disagree)),
        "reading": ("Hit rate = how often the rated direction had the sign of the day-1 excess move. A coin is 50 %. "
                    "The paired test is the disagreements: if the named rating wins them clearly more than half the "
                    "time, naming the company adds something the headline text does not (memory or real knowledge)."),
    }
