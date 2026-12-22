"""Sunset calendar (roadmap L-E4): every paper test has a written review date and a stop condition.

Display only. Nothing is retired by a job: a retirement is the owner's decision at the review, and a change to a
registered cell still needs its ADR amendment and new registration. ``tests/test_sunset.py`` fails when a desk
cell or a forward-lab signal has no entry here.
"""
from __future__ import annotations

from datetime import date
from typing import NamedTuple


class Sunset(NamedTuple):
    key: str
    name: str
    review_by: date
    stop_if: str


#: The forward review (G1) and the one-year review (G3) of the long-term roadmap.
G1 = date(2027, 3, 20)
G3 = date(2027, 12, 31)

_TECHNICAL = "Retired unless it beats a plain baseline after costs."
_CELL = "Retired unless it passes its registered test, or you give a reason to run it another year."
_SIGNAL = "Retired if its e-value is still 1 or less (no evidence for it)."

CALENDAR: tuple[Sunset, ...] = (
    Sunset("ta_trend:cfd", "Desk: moving-average cross", G3, _TECHNICAL),
    Sunset("ta_band:cfd", "Desk: Bollinger fade", G3, _TECHNICAL),
    Sunset("ta_rsi2:cfd", "Desk: RSI(2) dip", G3, _TECHNICAL),
    Sunset("hype_fade:cfd", "Desk: hype fade", G3, _CELL),
    Sunset("news_drift:cfd", "Desk: news drift", G3, _CELL),
    Sunset("owner_call:cfd", "Desk: your CFD calls", G3, _CELL),
    Sunset("strong_event:cfd", "Desk: strong event", G3, _CELL),
    Sunset("strong_day:cfd", "Desk: strong day", G3, _CELL),
    Sunset("index_momentum:cfd", "Desk: index rule (CFD)", G3, _CELL),
    Sunset("index_momentum:knockout", "Desk: index rule (knock-out)", G3, _CELL),
    Sunset("index_momentum:warrant", "Desk: index rule (warrant)", G3, _CELL),
    Sunset("owner_call:knockout", "Desk: your knock-out calls", G3, _CELL),
    Sunset("owner_call:warrant", "Desk: your warrant calls", G3, _CELL),
    Sunset("momentum_12_1", "Signal: 12-1 month momentum", G3, _SIGNAL),
    Sunset("momentum_without_largest_day", "Signal: momentum without its largest day", G3, _SIGNAL),
    Sunset("residual_momentum", "Signal: residual momentum", G3, _SIGNAL),
    Sunset("high_52w_ratio", "Signal: 52-week high", G3, _SIGNAL),
    Sunset("steady_climb", "Signal: steady climb", G3, _SIGNAL),
    Sunset("low_volatility", "Signal: low volatility", G3, _SIGNAL),
    Sunset("short_term_reversal", "Signal: one-month reversal", G3, _SIGNAL),
    Sunset("low_beta", "Signal: low beta", G3, _SIGNAL),
    Sunset("news_tone", "Signal: overnight headline reading", G3, _SIGNAL),
    Sunset("option_smirk", "Signal: option smirk", G3, _SIGNAL),
    Sunset("ml_pooled_ridge", "Signal: pooled ML ridge", G1, "Stays a shadow signal; it feeds nothing without your decision."),
    Sunset("etf_rules", "Slow ETF rules", G3, "Retired if not better on the worst fall, or costing over 3 points of return."),
    Sunset("regime_rule", "Plain regime rule", G3, "Dropped if the jump model's worst fall is over 1 point better."),
    Sunset("news_reaction", "News reaction table", G1, "An event type with no separation keeps its alert rank."),
    Sunset("ladder", "Capital ladder candidates", G3, "Demoted by their own harm test; a restart is a new, counted trial."),
)


def calendar_rows(today: date) -> list[dict[str, object]]:
    return [
        {"key": s.key, "name": s.name, "review_by": s.review_by.isoformat(), "stop_if": s.stop_if,
         "days_left": (s.review_by - today).days}
        for s in sorted(CALENDAR, key=lambda s: s.review_by)
    ]
