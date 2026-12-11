"""Reflection memory for the advisor loop (redesigned 2026-12-11).

What the advisor remembers is *measured*, not narrated. Each reflection tests a
small, fixed set of questions about the advisor's resolved calls and keeps an
answer only when the numbers support it; the model never writes a lesson.

Why it was rebuilt (prod audit, 150 stored lessons, 2026-12-11): free-text
reflection by the LLM produced one trade turned into a rule, the same lesson
every day, contradictions, invented causes and wrong sectors; the checked
version that followed found nothing for a month because it demanded 20
resolved trades *per sleeve since the last reset* when a sleeve resolves
about 8 calls in two months, and because the evolution round skipped
reflection whenever the strategy's own scorecard had no resolved call.
Research agrees on the failure: outcome-credited memory mostly tracks the
market, not the memory (MemTrial, arXiv 2610.11732), so a lesson has to be
(1) measured against the benchmark, (2) pooled over enough independent
evidence, (3) gated by a multiple-testing correction and (4) confirmed on calls
made *after* it was adopted before it is trusted.

Design
- **Scope.** A forecast's excess return over EUNL.DE does not depend on the
  book it was made in, so evidence is pooled over the advisor's whole lineage
  (every advisor sleeve, resets and clones included). Lessons belong to the
  lineage, not to one sleeve, so champion and challenger read the same memory.
- **Forecast lessons** answer six questions (buys, sells, calls at 60 %+
  confidence, calls under it, single stocks, funds). Each is a test on the mean
  excess per *ticker* (a ticker called ten times counts once), needs
  ``MIN_LESSON_N`` calls on ``MIN_SYMBOLS`` tickers, and all six are Holm
  corrected together. One lesson per family (direction, confidence,
  instrument) at most, so two lessons can never contradict each other.
- **Process lessons** are exact counts, not tests: how many calls the executor
  dropped (below the minimum ticket, no cash, sell cap) over the last 60 days.
  They are kept apart from forecast quality because a good forecast the
  executor cannot place is a plumbing problem, not a forecasting one.
- **Forward check.** From adoption on, the same group is scored on calls made
  after it. With ``FORWARD_MIN_N`` such calls, a lesson whose sign flipped is
  retired as refuted; one that held is marked confirmed.
- **Text** is a template filled with the numbers, with one instruction. The
  numbers in it cannot be wrong, because they are the ones that were tested.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.foundation.instrument_taxonomy import classify_instrument
from app.foundation.models.entities import (
    AdvisorScorecard,
    AdvisorStrategy,
    DiscoveryPrediction,
    LlmPortfolioDecision,
    PaperPortfolio,
    StrategyLesson,
)
from app.foundation.quant_metrics import holm_bonferroni

logger = logging.getLogger(__name__)

# Evidence thresholds. Calls, not trades: a call is one resolved prediction.
MIN_LESSON_N = 20
MIN_SYMBOLS = 8
# Holm-adjusted two-sided p across the six forecast questions.
MAX_P_ADJ = 0.10
FORWARD_MIN_N = 10
MAX_ACTIVE_LESSONS = 5
HIGH_CONFIDENCE = 0.6
COIN_FLIP_BRIER = 0.25
# Two findings resting on more than this share of the same calls are one finding.
OVERLAP_MAX = 0.6
PROCESS_WINDOW_DAYS = 60
PROCESS_MIN_CALLS = 20
PROCESS_MIN_SHARE = 0.25

FORECAST_KEYS: tuple[str, ...] = (
    "buys", "sells", "high_confidence", "low_confidence", "equities", "funds",
)
PROCESS_KEYS: tuple[str, ...] = ("process_ticket", "process_cash", "process_sell_cap", "process_turnover")
# The groups ``track_record_stats`` reports (kept for the decision prompt and the API).
STAT_KEYS: tuple[str, ...] = ("all", *FORECAST_KEYS, *PROCESS_KEYS)
VERDICTS: tuple[str, ...] = ("working", "not_working")

_FAMILY = {
    "buys": "direction", "sells": "direction",
    "high_confidence": "confidence", "low_confidence": "confidence",
    "equities": "instrument", "funds": "instrument",
}
_CONFIDENCE_BINS: tuple[tuple[float, float], ...] = ((0.0, 0.5), (0.5, 0.65), (0.65, 1.0001))
_DIRECTIONS = ("buy", "sell", "bull", "bear")
# ``cycle.ADVISOR_MANDATE``, repeated here because cycle imports this module (a test pins the two together).
_LEGACY_ADVISOR_MANDATE = "advisor"


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


# ── Evidence ────────────────────────────────────────────────────────────────


def lineage_portfolio_ids(db: Session, user_id: str) -> list[str]:
    """Every advisor sleeve the user has had: current, retired and the legacy one."""
    ids = {
        pid for (pid,) in db.query(AdvisorStrategy.portfolio_id).filter(AdvisorStrategy.user_id == user_id)
        if pid
    }
    ids |= {
        p.id for p in db.query(PaperPortfolio.id).filter(
            PaperPortfolio.user_id == user_id, PaperPortfolio.mandate == _LEGACY_ADVISOR_MANDATE
        )
    }
    return sorted(ids)


def lineage_predictions(db: Session, user_id: str) -> list[DiscoveryPrediction]:
    """Resolved directional calls of the whole advisor lineage, oldest first."""
    ids = lineage_portfolio_ids(db, user_id)
    if not ids:
        return []
    return (
        db.query(DiscoveryPrediction)
        .filter(
            DiscoveryPrediction.user_id == user_id,
            DiscoveryPrediction.portfolio_id.in_(ids),
            DiscoveryPrediction.outcome_status == "resolved",
            DiscoveryPrediction.realised_return.isnot(None),
            DiscoveryPrediction.direction.in_(_DIRECTIONS),
        )
        .order_by(DiscoveryPrediction.predicted_at)
        .all()
    )


def _judged_excess(p: DiscoveryPrediction) -> float:
    """Return over the passive core in the bet's direction (raw move before the
    benchmark was recorded) — the same yardstick the scorecard's hit uses."""
    if p.excess_return is not None:
        return float(p.excess_return)
    return float(p.realised_return or 0.0)


def _conf(r: DiscoveryPrediction) -> float | None:
    return float(r.conviction) if r.conviction is not None else None


def _in_group(r: DiscoveryPrediction, key: str) -> bool:
    c = _conf(r)
    if key == "all":
        return True
    if key == "buys":
        return r.direction in ("buy", "bull")
    if key == "sells":
        return r.direction in ("sell", "bear")
    if key == "high_confidence":
        return c is not None and c >= HIGH_CONFIDENCE
    if key == "low_confidence":
        return c is not None and c < HIGH_CONFIDENCE
    if key == "equities":
        return classify_instrument(r.symbol) == "equity"
    if key == "funds":
        return classify_instrument(r.symbol) != "equity"
    return False


def _group_stats(rows: list[DiscoveryPrediction]) -> dict[str, Any]:
    n = len(rows)
    if n == 0:
        return {"n": 0, "hit_rate": None, "mean_excess_pct": None, "mean_confidence": None, "brier": None}
    excess = [_judged_excess(r) for r in rows]
    hits = [1 if e > 0 else 0 for e in excess]
    confs = [float(r.conviction) for r in rows if r.conviction is not None]
    pairs = [(float(r.conviction), h) for r, h in zip(rows, hits) if r.conviction is not None]
    return {
        "n": n,
        "hit_rate": round(sum(hits) / n, 3),
        "mean_excess_pct": round(100.0 * sum(excess) / n, 2),
        "mean_confidence": round(sum(confs) / len(confs), 3) if confs else None,
        "brier": round(sum((c - h) ** 2 for c, h in pairs) / len(pairs), 3) if pairs else None,
    }


def track_record_stats(
    db: Session, user_id: str, portfolio_id: str | None = None, *, lineage: bool = True
) -> dict[str, Any]:
    """The advisor's resolved directional calls, grouped; what the decision prompt shows the model.

    Pooled over the lineage by default (a sleeve resolves a handful of calls in
    two months, too few to say anything). ``lineage=False`` restricts it to one
    sleeve's current run.
    """
    if lineage:
        rows = lineage_predictions(db, user_id)
        since = _aware(rows[0].predicted_at) if rows else None
    else:
        portfolio = db.get(PaperPortfolio, portfolio_id) if portfolio_id else None
        since = _aware(portfolio.inception_at) if portfolio is not None else None
        rows = [
            r for r in lineage_predictions(db, user_id)
            if r.portfolio_id == portfolio_id and (since is None or (_aware(r.predicted_at) or since) >= since)
        ]
    groups = {key: [r for r in rows if _in_group(r, key)] for key in ("all", *FORECAST_KEYS)}
    bins = []
    for lo, hi in _CONFIDENCE_BINS:
        g = _group_stats([r for r in rows if (c := _conf(r)) is not None and lo <= c < hi])
        bins.append({
            "stated": f"{lo:.2f}-{min(hi, 1.0):.2f}",
            "n": g["n"],
            "mean_stated": g["mean_confidence"],
            "realised_hit_rate": g["hit_rate"],
        })
    return {
        "since": since.date().isoformat() if since else None,
        "benchmark": "EUNL.DE",
        "horizon_trading_days": 21,
        "groups": {key: _group_stats(members) for key, members in groups.items()},
        "calibration": {"brier": _group_stats(rows)["brier"], "coin_flip_brier": COIN_FLIP_BRIER, "bins": bins},
    }


# ── Findings ────────────────────────────────────────────────────────────────


@dataclass
class Finding:
    key: str
    kind: str  # "forecast" | "process"
    verdict: str | None
    text: str
    n: int
    rank: float
    tags: dict[str, Any] = field(default_factory=dict)
    members: frozenset[str] = frozenset()  # ids of the calls it rests on; not stored


def _cluster_test(rows: list[DiscoveryPrediction]) -> dict[str, Any] | None:
    """Mean excess per ticker, then a t-test over tickers (a repeat call is not new evidence)."""
    import numpy as np
    from scipy import stats as sps

    by_symbol: dict[str, list[float]] = {}
    for r in rows:
        by_symbol.setdefault(r.symbol, []).append(_judged_excess(r))
    means = np.array([float(np.mean(v)) for v in by_symbol.values()])
    k = len(means)
    if k < MIN_SYMBOLS or len(rows) < MIN_LESSON_N:
        return None
    sd = float(np.std(means, ddof=1))
    mean = float(np.mean(means))
    if sd <= 0:
        return None
    se = sd / k ** 0.5
    t = mean / se
    p = float(2 * sps.t.sf(abs(t), k - 1))
    half = float(sps.t.ppf(0.95, k - 1)) * se
    hits = [1 if _judged_excess(r) > 0 else 0 for r in rows]
    return {
        "n": len(rows), "k": k, "mean_pct": 100 * mean, "lo_pct": 100 * (mean - half), "hi_pct": 100 * (mean + half),
        "p": p, "hit": sum(hits) / len(hits),
    }


_TEXT: dict[tuple[str, str], str] = {
    ("buys", "not_working"): (
        "Buy calls trail EUNL.DE{ev}. Buy only when the case is clearly strong; otherwise hold the index fund."
    ),
    ("buys", "working"): "Buy calls beat EUNL.DE{ev}. Keep buying on the same kind of case.",
    ("sells", "not_working"): (
        "Names the advisor sold went on to beat EUNL.DE{ev}. Trim less; sell for concentration or cash, not on a hunch."
    ),
    ("sells", "working"): "Sell calls paid off against EUNL.DE{ev}. Keep trimming on the same kind of case.",
    ("high_confidence", "not_working"): (
        "Calls stated at 60%+ confidence trail EUNL.DE{ev}; the stated {conf}% came true {hit}% of the time. "
        "Do not size up on stated confidence."
    ),
    ("high_confidence", "working"): (
        "Calls stated at 60%+ confidence beat EUNL.DE{ev}. Stated confidence carries information; size up on it."
    ),
    ("low_confidence", "not_working"): (
        "Calls stated under 60% confidence trail EUNL.DE{ev}. Skip them and hold the index fund instead."
    ),
    ("low_confidence", "working"): "Calls stated under 60% confidence still beat EUNL.DE{ev}. Do not discard them.",
    ("equities", "not_working"): (
        "Single-stock calls trail EUNL.DE{ev}. Prefer the index fund unless the edge is clear."
    ),
    ("equities", "working"): "Single-stock calls beat EUNL.DE{ev}. Keep taking them.",
    ("funds", "not_working"): "Fund and ETF calls trail EUNL.DE{ev}. Avoid switching between funds.",
    ("funds", "working"): "Fund and ETF calls beat EUNL.DE{ev}. Keep using them.",
}


def _evidence(res: dict[str, Any]) -> str:
    return (
        f" ({res['n']} calls on {res['k']} tickers: mean {res['mean_pct']:+.1f} pp, "
        f"90% interval {res['lo_pct']:+.1f} to {res['hi_pct']:+.1f}, {res['hit'] * 100:.0f}% beat it)"
    )


def forecast_findings(rows: list[DiscoveryPrediction]) -> list[Finding]:
    """The forecast questions the evidence answers, at most one per family."""
    tested: list[tuple[str, dict[str, Any], list[DiscoveryPrediction]]] = []
    for key in FORECAST_KEYS:
        members = [r for r in rows if _in_group(r, key)]
        res = _cluster_test(members)
        if res is not None:
            tested.append((key, res, members))
    # Holm over all six questions, so that testing six things does not make a lucky one look real.
    adjusted = holm_bonferroni([res["p"] for _, res, _ in tested] + [1.0] * (len(FORECAST_KEYS) - len(tested)))
    best: dict[str, Finding] = {}
    for (key, res, members), p_adj in zip(tested, adjusted):
        if p_adj > MAX_P_ADJ or res["mean_pct"] == 0:
            continue
        verdict = "working" if res["mean_pct"] > 0 else "not_working"
        confs = [c for r in members if (c := _conf(r)) is not None]
        text = _TEXT[(key, verdict)].format(
            ev=_evidence(res),
            conf=f"{100 * sum(confs) / len(confs):.0f}" if confs else "?",
            hit=f"{res['hit'] * 100:.0f}",
        )
        finding = Finding(
            key=key, kind="forecast", verdict=verdict, text=text, n=res["n"], rank=round(1.0 - p_adj, 4),
            members=frozenset(r.id for r in members),
            tags={
                "stat": key, "kind": "forecast", "verdict": verdict, "n": res["n"], "k": res["k"],
                "mean_excess_pct": round(res["mean_pct"], 2), "p_adj": round(p_adj, 4),
                "hit_rate": round(res["hit"], 3),
            },
        )
        family = _FAMILY[key]
        if family not in best or finding.rank > best[family].rank:
            best[family] = finding
    # Groups overlap (single stocks contain buys contain high-confidence calls), so one weak spot can pass
    # as three questions. Keep the best-supported finding of any set of mostly shared calls.
    kept: list[Finding] = []
    for f in sorted(best.values(), key=lambda f: -f.rank):
        if all(len(f.members & k.members) / max(1, len(f.members | k.members)) < OVERLAP_MAX for k in kept):
            kept.append(f)
    return kept


_PROCESS_TEXT = {
    "process_ticket": (
        "{skipped} of {calls} buy/sell calls ({share}%) in the last {days} days were dropped as below the "
        "€{ticket} minimum order, so the call changed nothing. Propose a target weight at least €{ticket} "
        "away from the current position, or hold."
    ),
    "process_cash": (
        "{skipped} of {calls} buy/sell calls ({share}%) in the last {days} days found no cash. Fund a buy "
        "with a sell in the same review, or hold."
    ),
    "process_turnover": (
        "{skipped} of {calls} buy/sell calls ({share}%) in the last {days} days hit the daily turnover cap. "
        "Propose fewer, higher-conviction changes; the cap drops the least convinced first."
    ),
    "process_sell_cap": (
        "{skipped} of {calls} buy/sell calls ({share}%) in the last {days} days hit the sell cap. "
        "A position bought recently cannot be sold yet; do not call a sell on one."
    ),
}


def _skip_category(reason: str) -> str | None:
    text = reason.lower()
    # "unfundable" mentions the minimum ticket too, but the cause is cash.
    if "unfundable" in text or "insufficient" in text or "no cash" in text:
        return "process_cash"
    if "minimum ticket" in text:
        return "process_ticket"
    if "sell cap" in text:
        return "process_sell_cap"
    if "turnover cap" in text:
        return "process_turnover"
    return None


def process_findings(db: Session, user_id: str, *, now: datetime | None = None) -> list[Finding]:
    """How many calls the executor dropped, and why. Counts, not inferences."""
    now = now or datetime.now(UTC)
    ids = lineage_portfolio_ids(db, user_id)
    if not ids:
        return []
    since = now - timedelta(days=PROCESS_WINDOW_DAYS)
    rows = (
        db.query(LlmPortfolioDecision)
        .filter(LlmPortfolioDecision.portfolio_id.in_(ids), LlmPortfolioDecision.review_date >= since)
        .all()
    )
    calls = 0
    counts: dict[str, int] = {}
    min_ticket = None
    for row in rows:
        try:
            payload = json.loads(row.decision_json or "{}")
        except ValueError:
            continue
        calls += sum(1 for d in payload.get("decisions") or [] if d.get("action") in ("buy", "sell"))
        flow = payload.get("trade_flow") or {}
        if flow.get("min_ticket_eur"):
            min_ticket = float(flow["min_ticket_eur"])
        for s in payload.get("skipped") or []:
            cat = _skip_category(str(s.get("reason") or ""))
            if cat:
                counts[cat] = counts.get(cat, 0) + 1
    out: list[Finding] = []
    if calls < PROCESS_MIN_CALLS:
        return out
    for key in PROCESS_KEYS:
        skipped = counts.get(key, 0)
        share = skipped / calls
        if share < PROCESS_MIN_SHARE:
            continue
        text = _PROCESS_TEXT[key].format(
            skipped=skipped, calls=calls, share=f"{share * 100:.0f}", days=PROCESS_WINDOW_DAYS,
            ticket=f"{min_ticket:,.0f}" if min_ticket else "?",
        )
        out.append(Finding(
            key=key, kind="process", verdict=None, text=text, n=calls, rank=round(share, 4),
            tags={"stat": key, "kind": "process", "n": calls, "skipped": skipped, "share": round(share, 3)},
        ))
    return out


# ── Memory ──────────────────────────────────────────────────────────────────


def _forward_check(rows: list[DiscoveryPrediction], lesson: StrategyLesson) -> dict[str, Any]:
    """The lesson's group scored on calls made after the lesson was adopted."""
    tags = lesson.tags_json or {}
    adopted = _aware(datetime.fromisoformat(tags["adopted_at"])) if tags.get("adopted_at") else _aware(lesson.created_at)
    later = [
        r for r in rows
        if _in_group(r, str(tags.get("stat"))) and adopted is not None and (_aware(r.predicted_at) or adopted) > adopted
    ]
    if len(later) < FORWARD_MIN_N:
        return {"status": "pending", "n_after": len(later)}
    excess = [_judged_excess(r) for r in later]
    mean = sum(excess) / len(excess)
    agrees = (mean > 0) == (tags.get("verdict") == "working")
    return {
        "status": "confirmed" if agrees else "refuted", "n_after": len(later),
        "mean_excess_pct_after": round(100 * mean, 2),
    }


def retire_unverified_lessons(db: Session, user_id: str) -> int:
    """Deactivate lessons that cite no measured group (the free-text lessons of before 2026-12-11)."""
    retired = 0
    for lesson in db.query(StrategyLesson).filter(StrategyLesson.user_id == user_id, StrategyLesson.active.is_(True)):
        if (lesson.tags_json or {}).get("stat") not in STAT_KEYS or "kind" not in (lesson.tags_json or {}):
            lesson.active = False
            retired += 1
    db.flush()
    return retired


def reflect_on_cycle(
    db: Session,
    strategy: AdvisorStrategy,
    scorecard: AdvisorScorecard | None = None,
    *,
    now: datetime | None = None,
) -> list[StrategyLesson]:
    """Re-derive the advisor's lessons from its resolved calls and the executor's record.

    Idempotent: one living lesson per question. A lesson whose evidence still
    holds is refreshed in place, one whose evidence is gone or whose sign
    flipped is retired, a new finding becomes a new lesson. Returns the newly
    created rows (possibly none: an empty answer is a valid answer).
    """
    now = now or datetime.now(UTC)
    user_id = strategy.user_id
    retire_unverified_lessons(db, user_id)
    rows = lineage_predictions(db, user_id)
    findings = {f.key: f for f in [*forecast_findings(rows), *process_findings(db, user_id, now=now)]}

    active: dict[str, StrategyLesson] = {
        str((row.tags_json or {}).get("stat")): row
        for row in db.query(StrategyLesson)
        .filter(StrategyLesson.user_id == user_id, StrategyLesson.active.is_(True))
        .order_by(StrategyLesson.created_at)
        if (row.tags_json or {}).get("stat")
    }
    created: list[StrategyLesson] = []
    for key, old in active.items():
        tags = dict(old.tags_json or {})
        found = findings.get(key)
        if found is None:
            # Gone because later calls went the other way is a refutation; gone for want of evidence is not.
            forward = _forward_check(rows, old) if tags.get("kind") == "forecast" else {"status": "counted"}
            old.active = False
            tags.update(forward)
            if forward["status"] != "refuted":
                tags["status"] = "no longer supported"
            old.tags_json = tags
            continue
        if found.verdict != tags.get("verdict"):
            old.active = False
            tags["status"] = "reversed"
            old.tags_json = tags
            continue
        forward = _forward_check(rows, old) if found.kind == "forecast" else {"status": "counted"}
        if forward["status"] == "refuted":
            old.active = False
            tags.update(forward)
            old.tags_json = tags
            findings.pop(key, None)  # the same pooled aggregate must not re-create it in this call
            continue
        old.lesson_text = found.text
        old.rank = found.rank
        old.tags_json = {**found.tags, "adopted_at": tags.get("adopted_at") or old.created_at.isoformat(), **forward}
        del findings[key]
    # A refuted lesson stays retired until the pooled evidence has grown by a full minimum sample:
    # the aggregate alone is what the later calls just contradicted.
    for old_row in db.query(StrategyLesson).filter(StrategyLesson.user_id == user_id, StrategyLesson.active.is_(False)):
        t = old_row.tags_json or {}
        blocked = findings.get(str(t.get("stat")))
        if (
            t.get("status") == "refuted" and blocked is not None and blocked.verdict == t.get("verdict")
            and int(blocked.tags.get("n") or 0) < int(t.get("n") or 0) + MIN_LESSON_N
        ):
            findings.pop(str(t.get("stat")), None)
    # A finding in a family that already has a living lesson on another question would contradict it
    # only if the verdicts differ; families are one-per-finding by construction, so just add.
    for key, found in findings.items():
        lesson = StrategyLesson(
            user_id=user_id, strategy_id=strategy.id, portfolio_id=strategy.portfolio_id,
            lesson_text=found.text, rank=found.rank,
            tags_json={**found.tags, "adopted_at": now.isoformat(), "status": "pending" if found.kind == "forecast" else "counted"},
            source_scorecard_id=scorecard.id if scorecard is not None else None, active=True,
        )
        db.add(lesson)
        created.append(lesson)
    db.flush()

    living = (
        db.query(StrategyLesson)
        .filter(StrategyLesson.user_id == user_id, StrategyLesson.active.is_(True))
        .order_by(StrategyLesson.rank.desc(), StrategyLesson.created_at.desc())
        .all()
    )
    for lesson in living[MAX_ACTIVE_LESSONS:]:
        lesson.active = False
    db.flush()
    logger.info("reflection: %d new lesson(s), %d living for user %s", len(created), min(len(living), MAX_ACTIVE_LESSONS), user_id)
    return created


def get_active_lessons(db: Session, strategy_id: str, *, limit: int = MAX_ACTIVE_LESSONS) -> list[str]:
    """The advisor's living lessons, best-evidenced first, each with the evidence it rests on.

    Lessons belong to the lineage, so every strategy reads the same ones.
    """
    strategy = db.get(AdvisorStrategy, strategy_id)
    if strategy is None:
        return []
    rows = (
        db.query(StrategyLesson)
        .filter(StrategyLesson.user_id == strategy.user_id, StrategyLesson.active.is_(True))
        .order_by(StrategyLesson.rank.desc(), StrategyLesson.created_at.desc())
        .all()
    )
    out: list[str] = []
    for r in rows:
        tags = r.tags_json or {}
        if tags.get("stat") not in STAT_KEYS or "kind" not in tags:
            continue
        label = "process" if tags["kind"] == "process" else f"forecast, {tags.get('status', 'pending')}"
        out.append(f"[{label}] {r.lesson_text}")
        if len(out) >= limit:
            break
    return out
