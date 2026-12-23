"""Plain names for the desk's scored cells, for messages and the weekly digest (a leaf module; only the language helper)."""
from __future__ import annotations

from app.foundation.lang import tr

CELL_NAMES: dict[str, str] = {
    "ta_trend:cfd": "EMA cross",
    "ta_band:cfd": "Bollinger fade",
    "ta_rsi2:cfd": "RSI(2) dip in an uptrend",
    "hype_fade:cfd": "hype fade",
    "news_drift:cfd": "news drift",
    "owner_call:cfd": "your /idea call",
    "strong_event:cfd": "strong event",
    "strong_day:cfd": "strong day",
    "owner_call:knockout": "your /idea call (knock-out)",
    "owner_call:warrant": "your /idea call (warrant)",
    "index_momentum:cfd": "index rule (CFD)",
    "index_momentum:knockout": "index rule (knock-out)",
    "index_momentum:warrant": "index rule (warrant)",
}


# Telegram runs without a request language, so its messages stay English.
CELL_NAMES_DE: dict[str, str] = {
    "ta_trend:cfd": "EMA-Kreuzung",
    "ta_band:cfd": "Bollinger-Gegenbewegung",
    "ta_rsi2:cfd": "RSI(2)-Rücksetzer im Aufwärtstrend",
    "hype_fade:cfd": "Gegen den Hype",
    "news_drift:cfd": "Nachrichten-Drift",
    "owner_call:cfd": "Ihr /idea-Signal",
    "strong_event:cfd": "starkes Ereignis",
    "strong_day:cfd": "starker Tag",
    "owner_call:knockout": "Ihr /idea-Signal (Knock-out)",
    "owner_call:warrant": "Ihr /idea-Signal (Optionsschein)",
    "index_momentum:cfd": "Indexregel (CFD)",
    "index_momentum:knockout": "Indexregel (Knock-out)",
    "index_momentum:warrant": "Indexregel (Optionsschein)",
}


def cell_name(cell: str) -> str:
    """The plain name of a cell id, or the id itself for an unknown one."""
    english = CELL_NAMES.get(cell)
    return cell if english is None else tr(english, CELL_NAMES_DE[cell])
