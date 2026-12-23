"""The algorithmic-trading section's candidate list as plain data (ADR 0029 Amendment 1).

Mirrors ``docs/plan-algo-strategy-cards-2026-11-25.md``. Nothing here is registered, funded or
scored: the cards are drafts until the owner approves a start date. Pure data, no database.
"""
from __future__ import annotations

from typing import Any

from app.foundation.lang import current_lang

STATUS = "research_only"
FAMILY = "slow_etf"
MAX_ARMS = 3

CARDS: list[dict[str, Any]] = [
    {"id": "sma10_switch", "name": "10-month moving-average switch", "quantpedia": "#0001 Asset Class Trend-Following",
     "verdict_class": "risk overlay", "turnover": "3-4 round trips a year in total",
     "summary": "Hold each sleeve while its month-end close is above its 10-month average, else cash.",
     "prior": "No reliable excess return expected; the possible value is a smaller drawdown."},
    {"id": "tsmom12_volscale", "name": "12-month trend, volatility-scaled", "quantpedia": "Time Series Momentum (#0118)",
     "verdict_class": "risk overlay", "turnover": "monthly rescaling",
     "summary": "Weight 0 to 1 from the sign of the 12-month return, scaled to a 10 % volatility target.",
     "prior": "Out-of-sample evidence for volatility scaling is negative; this arm exists to measure it."},
    {"id": "sma10_switch_bond", "name": "Moving-average switch into bonds", "quantpedia": "Paired Switching",
     "verdict_class": "risk overlay", "turnover": "3-4 round trips a year in total",
     "summary": "As the first card, with an aggregate-bond UCITS ETF instead of cash as the exit leg.",
     "prior": "Same family and evidence as the first card."},
]

NOT_CARDED: list[dict[str, str]] = [
    {"quantpedia": "#0002 Momentum Asset Allocation", "why": "Top 3 of 5 by 12-month return; reported drawdown -47.8 % "
     "is not a risk overlay, so it would need the alpha gate. Same family, which is capped at three arms."},
    {"quantpedia": "#0005 FX Carry", "why": "Needs currency forwards or CFDs: leverage, financing and no UCITS route. "
     "Not a slow long-only ETF rule."},
    {"quantpedia": "#0008 Currency Momentum", "why": "Same instrument problem as FX carry, plus monthly turnover in a small pot."},
    {"quantpedia": "#0009 Currency Value (PPP)", "why": "Same instrument problem; a multi-year signal that cannot be verified in our horizon."},
    {"quantpedia": "#0021 Commodity Momentum", "why": "Needs commodity futures; the UCITS commodity ETFs carry roll yield that the paper does not model."},
    {"quantpedia": "#0031 Equity Seasonality", "why": "Quantpedia rates it weak with a negative out-of-sample test of its own; watch item, not registered."},
]

# Paper cells: pre-registered rules scored on paper only, outside the slow-ETF family cap. Nothing is funded.
PAPER_CELLS: list[dict[str, Any]] = [
    {"id": "trend100_state", "name": "Slow trend with a state exit on indices, commodities and FX",
     "rule": "Enter on a 100-day high or low close; exit when the close crosses back through the 50-day EMA or a 5 ATR stop "
             "is hit. No fixed holding time.",
     "instruments": "Tech 100, S&P 500, DAX, EU 50; gold, silver, WTI, Brent, copper; six USD pairs (daily bars)",
     "verdict_class": "alpha candidate",
     "evidence": "Best-evidenced family in the research (diversified futures, decades); thin on a few CFDs, which cost "
                 "several times a futures contract.",
     "status": "replay written, not yet run on real prices",
     "test": "scripts/trend_replay.py: six declared trials, Holm, side placebo, quarter-block bootstrap; null unless "
             "every part of the frozen rule is met."},
]


# German wording of the card texts, keyed by the English string. Titles of published papers stay English.
_DE: dict[str, str] = {
    "10-month moving-average switch": "Umschalten am 10-Monats-Durchschnitt",
    "risk overlay": "Risiko-Zusatzregel",
    "3-4 round trips a year in total": "insgesamt 3–4 Käufe und Verkäufe pro Jahr",
    "Hold each sleeve while its month-end close is above its 10-month average, else cash.":
        "Jeden Baustein halten, solange sein Monatsschluss über dem 10-Monats-Durchschnitt liegt, sonst Cash.",
    "No reliable excess return expected; the possible value is a smaller drawdown.":
        "Keine verlässliche Mehrrendite erwartet; der mögliche Nutzen ist ein kleinerer Rückgang.",
    "12-month trend, volatility-scaled": "12-Monats-Trend, nach Schwankung gewichtet",
    "monthly rescaling": "monatliche Anpassung",
    "Weight 0 to 1 from the sign of the 12-month return, scaled to a 10 % volatility target.":
        "Gewicht 0 bis 1 nach dem Vorzeichen der 12-Monats-Rendite, skaliert auf 10 % Zielschwankung.",
    "Out-of-sample evidence for volatility scaling is negative; this arm exists to measure it.":
        "Die Belege außerhalb der Stichprobe für die Schwankungsgewichtung sind negativ; diese Variante soll sie messen.",
    "Moving-average switch into bonds": "Umschalten in Anleihen am Durchschnitt",
    "alpha candidate": "Alpha-Kandidat",
    "As the first card, with an aggregate-bond UCITS ETF instead of cash as the exit leg.":
        "Wie die erste Karte, aber mit einem breiten Anleihen-UCITS-ETF statt Cash als Ausstieg.",
    "Same family and evidence as the first card.": "Gleiche Familie und Belege wie die erste Karte.",
    "Top 3 of 5 by 12-month return; reported drawdown -47.8 % is not a risk overlay, so it would need the alpha gate. "
    "Same family, which is capped at three arms.":
        "Die 3 besten von 5 nach 12-Monats-Rendite; der berichtete Rückgang von −47,8 % ist keine Risikoregel, "
        "dafür bräuchte es also die Alpha-Hürde. Gleiche Familie, die auf drei Varianten begrenzt ist.",
    "Needs currency forwards or CFDs: leverage, financing and no UCITS route. Not a slow long-only ETF rule.":
        "Braucht Devisentermingeschäfte oder CFDs: Hebel, Finanzierung und kein UCITS-Weg. Keine träge ETF-Regel nur mit Käufen.",
    "Same instrument problem as FX carry, plus monthly turnover in a small pot.":
        "Gleiches Produktproblem wie beim FX-Carry, dazu monatlicher Umschlag bei kleinem Kapital.",
    "Same instrument problem; a multi-year signal that cannot be verified in our horizon.":
        "Gleiches Produktproblem; ein mehrjähriges Signal, das sich in unserem Zeitraum nicht prüfen lässt.",
    "Needs commodity futures; the UCITS commodity ETFs carry roll yield that the paper does not model.":
        "Braucht Rohstoff-Futures; die UCITS-Rohstoff-ETFs haben Rollerträge, die die Studie nicht abbildet.",
    "Quantpedia rates it weak with a negative out-of-sample test of its own; watch item, not registered.":
        "Quantpedia bewertet es als schwach, mit negativem eigenen Test außerhalb der Stichprobe; nur Beobachtung, nicht registriert.",
    "Slow trend with a state exit on indices, commodities and FX": "Langsamer Trend mit Zustandsausstieg bei Indizes, Rohstoffen und Devisen",
    "Enter on a 100-day high or low close; exit when the close crosses back through the 50-day EMA or a 5 ATR stop "
    "is hit. No fixed holding time.":
        "Einstieg bei einem Schlusskurs am 100-Tage-Hoch oder -Tief; Ausstieg, wenn der Schlusskurs die 50-Tage-EMA "
        "wieder kreuzt oder ein Stop bei 5 ATR greift. Keine feste Haltedauer.",
    "Tech 100, S&P 500, DAX, EU 50; gold, silver, WTI, Brent, copper; six USD pairs (daily bars)":
        "Tech 100, S&P 500, DAX, EU 50; Gold, Silber, WTI, Brent, Kupfer; sechs USD-Paare (Tageskurse)",
    "Best-evidenced family in the research (diversified futures, decades); thin on a few CFDs, which cost several "
    "times a futures contract.":
        "Die am besten belegte Familie der Forschung (breit gestreute Futures, Jahrzehnte); dünn bei wenigen CFDs, "
        "die ein Mehrfaches eines Futures kosten.",
    "replay written, not yet run on real prices": "Rückrechnung geschrieben, noch nicht mit echten Kursen gelaufen",
    "scripts/trend_replay.py: six declared trials, Holm, side placebo, quarter-block bootstrap; null unless every "
    "part of the frozen rule is met.":
        "scripts/trend_replay.py: sechs angemeldete Versuche, Holm, Seiten-Placebo, Quartalsblock-Bootstrap; "
        "kein Ergebnis, solange nicht jeder Teil der festen Regel erfüllt ist.",
}


def localised(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The rows with their texts in the request's language; unknown strings (ids, paper titles) stay."""
    if current_lang() != "de":
        return rows
    return [{k: _DE.get(v, v) if isinstance(v, str) else v for k, v in row.items()} for row in rows]
