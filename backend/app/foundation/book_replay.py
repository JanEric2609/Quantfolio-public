"""Replay past crises on today's book (roadmap R3, 21 Dec 2026).

For each named episode (``stress_episodes.EPISODES``) the book's present weights are held buy-and-hold through the
window, each holding following its own euro closes. A holding whose history does not cover the window follows the
benchmark (or the S&P 500 in euros) instead and is counted as a proxy; one with neither is left out and the
uncovered share is reported. Nothing forecasts: this is what those weights would have done, with today's funds'
past prices, not what the owner's book did.

``replay_window`` is pure (closes in, numbers out); ``book_replay`` gathers positions and series.
"""
from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from app.foundation.stress_episodes import EPISODES, PROXY_SYMBOLS, Episode, peak_to_trough

WEEK = 5  # trading days


def _window(closes: dict[str, float], start: str, end: str) -> dict[str, float]:
    return {d: c for d, c in closes.items() if start <= d <= end and c > 0}


def _forward_filled(closes: dict[str, float], days: list[str]) -> dict[str, float] | None:
    """The series on ``days``, carrying the last close forward; None if it has no bar on or before the first day."""
    out: dict[str, float] = {}
    keys = sorted(closes)
    i, last = 0, None
    for d in days:
        while i < len(keys) and keys[i] <= d:
            last = closes[keys[i]]
            i += 1
        if last is None:
            return None
        out[d] = last
    return out


def replay_window(
    weights: dict[str, float],
    series: dict[str, dict[str, float]],
    proxy: dict[str, float] | None,
    episode: Episode,
) -> dict[str, Any]:
    """One episode on one set of weights.

    ``weights`` maps a holding key to its share of the securities value; ``series`` maps a key to its euro closes
    (a missing or short series means no own history). Returns ``available: False`` when no holding can be followed.
    """
    own: dict[str, dict[str, float]] = {}
    proxied: list[str] = []
    for key in weights:
        w = _window(series.get(key) or {}, episode.start, episode.end)
        if peak_to_trough(w, episode.start, episode.end) is not None:
            own[key] = w
        elif proxy is not None:
            proxied.append(key)
    pw = _window(proxy or {}, episode.start, episode.end)
    if proxied and peak_to_trough(pw, episode.start, episode.end) is None:
        proxied = []
    followed = [*own, *proxied]
    total = sum(weights.values())
    covered = sum(weights[k] for k in followed)
    if not followed or total <= 0 or covered <= 0:
        return {"id": episode.id, "label": episode.label, "available": False}
    days = sorted({d for s in [*own.values(), *([pw] if proxied else [])] for d in s})
    paths: dict[str, dict[str, float]] = {}
    for key in followed:
        filled = _forward_filled(own.get(key) or pw, days)
        if filled is None:
            continue
        base = filled[days[0]]
        paths[key] = {d: v / base for d, v in filled.items()}
    wsum = sum(weights[k] for k in paths)
    if wsum <= 0:
        return {"id": episode.id, "label": episode.label, "available": False}
    # A holding whose first bar came too late to follow is not covered: count shares from what was actually replayed.
    own = {k: v for k, v in own.items() if k in paths}
    proxied = [k for k in proxied if k in paths]
    covered = sum(weights[k] for k in paths)
    value = {d: sum(weights[k] / wsum * paths[k][d] for k in paths) for d in days}
    dd = peak_to_trough(value, episode.start, episode.end)
    ordered = [value[d] for d in days]
    daily = [ordered[i] / ordered[i - 1] - 1 for i in range(1, len(ordered))]
    weekly = [ordered[i] / ordered[i - WEEK] - 1 for i in range(WEEK, len(ordered))]
    recovered = None
    if dd is not None:
        peak_v = value[dd["peak"]]
        after = [d for d in days if d > dd["trough"] and value[d] >= peak_v]
        recovered = (date.fromisoformat(after[0]) - date.fromisoformat(dd["peak"])).days if after else None
    return {
        "id": episode.id, "label": episode.label, "available": True,
        "book_fall": dd["shock"] if dd else None, "peak": dd["peak"] if dd else None, "trough": dd["trough"] if dd else None,
        "worst_day": round(min(daily), 4) if daily else None, "worst_week": round(min(weekly), 4) if weekly else None,
        "days_peak_to_recovery": recovered,  # None: not back at the peak inside the window
        "own_history_share": round(sum(weights[k] for k in own) / total, 4),
        "proxy_share": round(sum(weights[k] for k in proxied) / total, 4),
        "uncovered_share": round(1 - covered / total, 4),
    }


def book_replay(db: Session, user_id: str) -> dict[str, Any]:
    from app.foundation.eur_prices import benchmark_ticker, eur_closes
    from app.foundation.live_positions import asset_type_for, combined_positions

    positions = [
        p for p in combined_positions(db, user_id, include_unreconciled=True)
        if p.value > 0 and asset_type_for(p.security_type) != "derivative"
    ]
    base: dict[str, Any] = {"estimate": True, "not_tax_advice": True, "currency": "EUR"}
    total = float(sum(p.value for p in positions))
    if total <= 0:
        return {**base, "available": False, "reason": "No synced securities yet."}
    weights = {p.key: float(p.value) / total for p in positions}
    earliest = min(e.start for e in EPISODES)
    days = (date.today() - date.fromisoformat(earliest)).days + 30
    series = {p.key: eur_closes(db, p.ticker, days=days) if p.ticker else {} for p in positions}
    proxies = [eur_closes(db, symbol, days=days) for symbol in (benchmark_ticker(db), *(s for s, _ in PROXY_SYMBOLS))]
    rows = []
    for e in EPISODES:
        # the first stand-in series that covers this episode's window (the benchmark may start after 2008)
        proxy = next((c for c in proxies if c and peak_to_trough(_window(c, e.start, e.end), e.start, e.end) is not None), None)
        rows.append(replay_window(weights, series, proxy, e))
    return {
        **base, "available": any(r["available"] for r in rows), "episodes": rows,
        "note": "Today's weights held through each past episode, each holding on its own prices where we have them "
                "(a stand-in index otherwise, marked). Not what your book did, and not a forecast.",
    }
