"""Algorithmic-trading section (ADR 0029): a read-only overview. No order path, no write endpoint."""
from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.decision.desk import closed_returns
from app.foundation.auth import current_user
from app.foundation.broker_fees import HALF_SPREAD_BPS
from app.foundation.core.db import get_db
from app.foundation.models.entities import (
    ForwardLabDaily,
    ForwardLabSnapshot,
    LadderCandidate,
    LadderEvidenceDaily,
    User,
)
from app.lab.algo_lab import (
    FUNDED_REGISTRY,
    calendar_rows,
    funded_ledger,
    pooled_e_bh,
    shrinkage_diagnostic,
    years_to_detect,
)
from app.lab.forward_lab import stored_summary as forward_lab_summary
from app.foundation.lang import current_lang
from app.lab.algo_lab import cards as algo_cards

router = APIRouter(prefix="/api/algo", tags=["algo"])

SHARPES = (0.5, 1.0, 1.5)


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


def _localised(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The rows with their texts in the request's language; unknown strings (ids, paper titles) stay."""
    if current_lang() != "de":
        return rows
    return [{k: _DE.get(v, v) if isinstance(v, str) else v for k, v in row.items()} for row in rows]


@router.get("/overview")
def overview(user: User = Depends(current_user)) -> dict[str, Any]:
    """Draft cards, the candidates not carded, and how long a verdict would take. Nothing is funded."""
    return {
        "status": algo_cards.STATUS,
        "paper_only": True,
        "funded_candidates": 0,
        "family": algo_cards.FAMILY,
        "max_arms": algo_cards.MAX_ARMS,
        "cards": _localised(algo_cards.CARDS),
        "not_carded": _localised(algo_cards.NOT_CARDED),
        "sunset": calendar_rows(date.today()),
        "paper_cells": _localised(algo_cards.PAPER_CELLS),
        "years_to_detect": [
            {"sharpe": s, "years": round(years_to_detect(s, trials=algo_cards.MAX_ARMS, alt_se=True), 1),
             "years_single_arm": round(years_to_detect(s, alt_se=True), 1)}
            for s in SHARPES
        ],
        "note": "Research only. Intraday and event rules stay on the paper desk as measured nulls (ADR 0027, 0028).",
    }


_Z90 = 1.645


def _ladder_e_values(db: Session, user_id: str) -> dict[str, float]:
    """The skill e-value each live ladder candidate holds today (valid at any stopping time)."""
    out: dict[str, float] = {}
    for cand in db.query(LadderCandidate).filter(
        LadderCandidate.user_id == user_id, LadderCandidate.retired_at.is_(None)
    ):
        latest = (
            db.query(LadderEvidenceDaily.e_skill)
            .filter(LadderEvidenceDaily.candidate_id == cand.id, LadderEvidenceDaily.e_skill.is_not(None))
            .order_by(LadderEvidenceDaily.day.desc())
            .first()
        )
        value = latest[0] if latest else None
        out[f"{cand.slot} (epoch {cand.epoch})"] = float(value) if value is not None else 1.0
    return out


def _signal_returns(db: Session, born: date) -> dict[str, list[tuple[str, float]]]:
    """Each forward-lab signal's day return, less half the stock spread on the weights it had to trade."""
    half_spread = HALF_SPREAD_BPS["stock"] / 10_000
    cost: dict[tuple[str, date], float] = {}
    previous: dict[str, dict[str, float]] = {}
    for snap in db.query(ForwardLabSnapshot).order_by(ForwardLabSnapshot.as_of):
        weights = (snap.weights_json or {}).get("efficient") or {}
        before = previous.get(snap.signal, {})
        traded = sum(abs(weights.get(s, 0.0) - before.get(s, 0.0)) for s in weights.keys() | before.keys())
        cost[(snap.signal, snap.as_of)] = traded * half_spread
        previous[snap.signal] = weights
    out: dict[str, list[tuple[str, float]]] = {}
    for row in db.query(ForwardLabDaily).filter(ForwardLabDaily.as_of >= born).order_by(ForwardLabDaily.as_of):
        if row.value_efficient is not None:
            net = float(row.value_efficient) - cost.get((row.signal, row.as_of), 0.0)
            out.setdefault(row.signal, []).append((row.as_of.isoformat(), net))
    return out


def _funded_observations(db: Session, user_id: str) -> dict[str, list[tuple[str, float]]]:
    """What each registered candidate has seen since it was born; see ``lab/algo_lab/funded.py``."""
    entries = {c.key: c for c in FUNDED_REGISTRY}
    born = min(c.born for c in FUNDED_REGISTRY)
    out = _signal_returns(db, born)
    ladder = (
        db.query(LadderCandidate.slot, LadderEvidenceDaily.day, LadderEvidenceDaily.x)
        .join(LadderEvidenceDaily, LadderEvidenceDaily.candidate_id == LadderCandidate.id)
        # A later epoch is a restart, which the ledger treats as a new candidate that must be funded first.
        .filter(LadderCandidate.user_id == user_id, LadderCandidate.epoch == 1,
                LadderEvidenceDaily.day >= born, LadderEvidenceDaily.x.is_not(None))
        .order_by(LadderEvidenceDaily.day)
    )
    for slot, day, x in ladder:
        out.setdefault(slot, []).append((day.isoformat(), float(x)))
    for cell, trades in closed_returns(db).items():
        entry = entries.get(cell)
        if entry is None:
            continue
        out[cell] = [(pos_id, value) for pos_id, day, value, spec in trades
                     if day >= entry.born and spec == entry.rule_hash]
    return out


@router.get("/pooled-evidence")
def pooled_evidence(db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict[str, Any]:
    """One e-BH over the forward-lab signals and the ladder candidates, plus the shrinkage view (A6).

    Read-only; the page is `/algo`. Nothing here gates money. ``funded`` is the funded promotion ledger (L-E2).
    """
    forward = forward_lab_summary(db)
    signals = [s for s in forward.get("signals", []) if s.get("days")]
    families = {
        "forward lab": {s["label"]: float(s["e_skill"]) for s in forward.get("signals", [])},
        "ladder": _ladder_e_values(db, user.id),
    }
    pooled = pooled_e_bh({k: v for k, v in families.items() if v})
    effects: list[float] = []
    ses: list[float] = []
    names: list[str] = []
    for s in signals:
        ci = s.get("ci90_daily")
        if s.get("mean_daily") is None or not ci:
            continue
        effects.append(float(s["mean_daily"]))
        ses.append((float(ci[1]) - float(ci[0])) / (2 * _Z90))
        names.append(s["label"])
    shrink = shrinkage_diagnostic(effects, ses)
    if shrink:
        shrink["rows"] = [
            {"name": n, "raw_daily": e, "shrunk_daily": h}
            for n, e, h in zip(names, effects, shrink.pop("shrunk"), strict=True)
        ]
    return {
        **pooled,
        "shrinkage": shrink,
        "funded": funded_ledger(_funded_observations(db, user.id)),
        "note": "Each e-value is the one the test holds today; e-processes stay valid whenever you look. Diagnostic only.",
    }
