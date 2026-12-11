"""Reflection memory tests: measured lessons, pooled over the advisor lineage (redesign 2026-12-11)."""
import json
import random
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

from conftest import _memory_db

from app.decision.advisor.llm_decision import decide_trades
from app.decision.advisor.reflection import (
    MAX_ACTIVE_LESSONS,
    forecast_findings,
    get_active_lessons,
    lineage_predictions,
    process_findings,
    reflect_on_cycle,
    track_record_stats,
)
from app.foundation.models.entities import (
    AdvisorStrategy,
    DiscoveryPrediction,
    LlmPortfolioDecision,
    PaperPortfolio,
    StrategyLesson,
    User,
)

NOW = datetime(2026, 12, 11, 12, tzinfo=UTC)


def _user(db) -> User:
    user = User(id=uuid4().hex, username="owner", password_hash="x")
    db.add(user)
    db.commit()
    return user


def _sleeve(db, user, name="Advisor Loop", managed_by="llm"):
    p = PaperPortfolio(user_id=user.id, name=name, initial_cash=Decimal(1000), baseline_value=Decimal(1000),
                       inception_at=NOW - timedelta(days=60), mandate=f"m-{uuid4().hex[:6]}", managed_by=managed_by)
    db.add(p)
    db.commit()
    return p


def _strategy(db, user, sleeve, role="champion") -> AdvisorStrategy:
    strat = AdvisorStrategy(user_id=user.id, role=role, config_json={}, portfolio_id=sleeve.id)
    db.add(strat)
    db.commit()
    return strat


def _calls(db, user, sleeve, n, excess, *, direction="buy", conf=0.7, days_ago=30, symbols=None, symbol_prefix="T"):
    """``n`` resolved calls with the given excess (a number or a callable i -> excess), one ticker each."""
    for i in range(n):
        at = NOW - timedelta(days=days_ago, hours=i)
        e = excess(i) if callable(excess) else excess
        db.add(DiscoveryPrediction(
            user_id=user.id, run_id="r", symbol=(symbols[i % len(symbols)] if symbols else f"{symbol_prefix}{i}.DE"),
            predicted_at=at, horizon_days=21, resolve_at=at + timedelta(days=30), direction=direction,
            conviction=conf, realised_return=e + 0.01, excess_return=e, outcome_status="resolved",
            portfolio_id=sleeve.id,
        ))
    db.commit()


def _noise(seed=1, scale=0.03, mean=0.0):
    rng = random.Random(seed)
    return lambda i: mean + rng.gauss(0, scale)


def test_enough_losing_buys_across_many_tickers_become_a_forecast_lesson():
    db = _memory_db()
    user = _user(db)
    sleeve = _sleeve(db, user)
    strat = _strategy(db, user, sleeve)
    _calls(db, user, sleeve, 40, _noise(1, 0.03, -0.03), direction="buy", conf=0.7)

    created = reflect_on_cycle(db, strat, now=NOW)
    db.commit()
    keys = {r.tags_json["stat"]: r for r in created}
    assert "buys" in keys and keys["buys"].tags_json["verdict"] == "not_working"
    text = keys["buys"].lesson_text
    assert "40 calls on 40 tickers" in text and "Buy calls trail EUNL.DE" in text
    lessons = get_active_lessons(db, strat.id)
    assert lessons and lessons[0].startswith("[forecast, pending]")


def test_one_ticker_called_many_times_is_one_piece_of_evidence():
    db = _memory_db()
    user = _user(db)
    sleeve = _sleeve(db, user)
    _calls(db, user, sleeve, 60, -0.05, symbols=["AAA.DE", "BBB.DE", "CCC.DE"])
    assert forecast_findings(lineage_predictions(db, user.id)) == []


def test_noise_produces_no_lesson():
    db = _memory_db()
    user = _user(db)
    sleeve = _sleeve(db, user)
    _calls(db, user, sleeve, 40, _noise(7, 0.04, 0.0), direction="buy", conf=0.7)
    _calls(db, user, sleeve, 30, _noise(8, 0.04, 0.0), direction="sell", conf=0.5, symbol_prefix="S")
    assert forecast_findings(lineage_predictions(db, user.id)) == []


def test_evidence_is_pooled_over_every_sleeve_of_the_lineage_even_after_a_reset():
    db = _memory_db()
    user = _user(db)
    old, new = _sleeve(db, user, "Advisor Challenger", managed_by="retired"), _sleeve(db, user)
    _strategy(db, user, old, "retired")
    _strategy(db, user, new)
    _calls(db, user, old, 20, _noise(2, 0.03, -0.04), symbol_prefix="A")
    _calls(db, user, new, 20, _noise(3, 0.03, -0.04), symbol_prefix="B")
    assert len(lineage_predictions(db, user.id)) == 40
    assert track_record_stats(db, user.id, new.id)["groups"]["all"]["n"] == 40
    assert track_record_stats(db, user.id, new.id, lineage=False)["groups"]["all"]["n"] == 20
    assert [f.key for f in forecast_findings(lineage_predictions(db, user.id))][0] in {"buys", "high_confidence", "equities"}


def test_a_family_yields_one_lesson_so_two_lessons_cannot_contradict():
    db = _memory_db()
    user = _user(db)
    sleeve = _sleeve(db, user)
    _calls(db, user, sleeve, 40, _noise(4, 0.03, -0.04), direction="buy", conf=0.7)
    _calls(db, user, sleeve, 40, _noise(5, 0.03, 0.04), direction="sell", conf=0.7, symbol_prefix="S")
    findings = forecast_findings(lineage_predictions(db, user.id))
    families = [f.key for f in findings]
    assert not ({"buys", "sells"} <= set(families))


def test_reflecting_twice_refreshes_in_place_and_never_duplicates():
    db = _memory_db()
    user = _user(db)
    sleeve = _sleeve(db, user)
    strat = _strategy(db, user, sleeve)
    _calls(db, user, sleeve, 40, _noise(1, 0.03, -0.03))
    first = reflect_on_cycle(db, strat, now=NOW)
    again = reflect_on_cycle(db, strat, now=NOW + timedelta(days=1))
    db.commit()
    assert first and again == []
    active = db.query(StrategyLesson).filter(StrategyLesson.active.is_(True)).all()
    assert len(active) == len(first) <= MAX_ACTIVE_LESSONS


def test_a_lesson_refuted_by_later_calls_is_retired_and_a_confirmed_one_is_marked():
    db = _memory_db()
    user = _user(db)
    sleeve = _sleeve(db, user)
    strat = _strategy(db, user, sleeve)
    _calls(db, user, sleeve, 40, _noise(1, 0.03, -0.04), days_ago=40)
    reflect_on_cycle(db, strat, now=NOW - timedelta(days=20))
    lesson = db.query(StrategyLesson).filter(StrategyLesson.active.is_(True)).first()
    adopted = lesson.tags_json["adopted_at"]
    assert lesson.tags_json["status"] == "pending"
    # Twelve calls made after adoption that win: the buy lesson is wrong.
    _calls(db, user, sleeve, 12, 0.10, days_ago=5, symbol_prefix="L")
    reflect_on_cycle(db, strat, now=NOW)
    db.refresh(lesson)
    assert adopted < NOW.isoformat()
    assert lesson.active is False and lesson.tags_json["status"] == "refuted"


def test_a_lesson_that_holds_on_later_calls_is_confirmed():
    db = _memory_db()
    user = _user(db)
    sleeve = _sleeve(db, user)
    strat = _strategy(db, user, sleeve)
    _calls(db, user, sleeve, 40, _noise(1, 0.03, -0.04), days_ago=40)
    reflect_on_cycle(db, strat, now=NOW - timedelta(days=20))
    _calls(db, user, sleeve, 12, -0.05, days_ago=5, symbol_prefix="L")
    reflect_on_cycle(db, strat, now=NOW)
    lesson = db.query(StrategyLesson).filter(StrategyLesson.tags_json["stat"].as_string() == "buys").first()
    assert lesson.active and lesson.tags_json["status"] == "confirmed" and lesson.tags_json["n_after"] == 12
    assert get_active_lessons(db, strat.id)[0].startswith("[forecast, confirmed]")


def _cycle_row(db, sleeve, *, calls, skipped_reasons, min_ticket=400, days_ago=3):
    payload = {
        "decisions": [{"ticker": f"T{i}", "action": "buy"} for i in range(calls)],
        "skipped": [{"ticker": "X", "action": "buy", "reason": r} for r in skipped_reasons],
        "trade_flow": {"min_ticket_eur": min_ticket},
    }
    db.add(LlmPortfolioDecision(portfolio_id=sleeve.id, review_date=NOW - timedelta(days=days_ago),
                                mandate="advisor", decision_json=json.dumps(payload), status="completed"))
    db.commit()


def test_dropped_orders_become_a_process_lesson_kept_apart_from_forecast_quality():
    db = _memory_db()
    user = _user(db)
    sleeve = _sleeve(db, user)
    strat = _strategy(db, user, sleeve)
    _cycle_row(db, sleeve, calls=30, skipped_reasons=["below minimum ticket (€20 < €400)"] * 12
               + ["unfundable — €30 available after funding sells, below the €400 minimum ticket"] * 3)
    found = {f.key: f for f in process_findings(db, user.id, now=NOW)}
    assert set(found) == {"process_ticket"}  # the unfundable ones count as cash (10 %), under the 25 % bar
    assert "12 of 30 buy/sell calls (40%)" in found["process_ticket"].text and "€400" in found["process_ticket"].text
    reflect_on_cycle(db, strat, now=NOW)
    assert get_active_lessons(db, strat.id) == [f"[process] {found['process_ticket'].text}"]


def test_few_calls_or_a_small_share_make_no_process_lesson():
    db = _memory_db()
    user = _user(db)
    sleeve = _sleeve(db, user)
    _cycle_row(db, sleeve, calls=10, skipped_reasons=["below minimum ticket (€20 < €400)"] * 9)
    _cycle_row(db, sleeve, calls=40, skipped_reasons=["below minimum ticket (€20 < €400)"] * 2, days_ago=100)
    assert process_findings(db, user.id, now=NOW) == []


def test_free_text_lessons_of_before_the_redesign_are_retired_and_never_shown():
    db = _memory_db()
    user = _user(db)
    sleeve = _sleeve(db, user)
    strat = _strategy(db, user, sleeve)
    db.add(StrategyLesson(user_id=user.id, strategy_id=strat.id, lesson_text="IBE.MC did well.", tags_json={"signals": ["buy"]},
                          rank=1.0, active=True))
    db.add(StrategyLesson(user_id=user.id, strategy_id=strat.id, lesson_text="Old checked one.",
                          tags_json={"stat": "buys", "verdict": "working", "n": 30}, rank=1.0, active=True))
    db.commit()
    assert get_active_lessons(db, strat.id) == []
    reflect_on_cycle(db, strat, now=NOW)
    assert db.query(StrategyLesson).filter(StrategyLesson.active.is_(True)).count() == 0


def test_champion_and_challenger_read_the_same_lessons_and_the_decision_prompt_carries_them():
    db = _memory_db()
    user = _user(db)
    sleeve, clone = _sleeve(db, user), _sleeve(db, user, "Advisor Challenger")
    champ, chall = _strategy(db, user, sleeve), _strategy(db, user, clone, "challenger")
    _calls(db, user, sleeve, 40, _noise(1, 0.03, -0.03))
    reflect_on_cycle(db, champ, now=NOW)
    reflect_on_cycle(db, chall, now=NOW)
    lessons = get_active_lessons(db, chall.id)
    assert lessons == get_active_lessons(db, champ.id) and lessons

    captured: dict = {}

    def _capture_llm(_db, messages):
        captured["system"] = messages[0]["content"]
        return json.dumps({"decisions": [{"ticker": "AAA", "action": "hold", "target_weight": 0.0, "thesis": "", "confidence": 0.5}]})

    from app.decision.advisor.decision import TradeProposal
    from app.decision.advisor.risk_gate import RiskGateResult

    proposal = TradeProposal(portfolio_id="p", suggested_weights={"AAA": 0.1}, mc_summaries={}, risk_envelope={},
                             current_book={}, optimizer_status="ok")
    gate = RiskGateResult(passed=True, envelope={}, ceilings={}, passing_symbols=["AAA"])
    decide_trades(db, proposal, gate, lessons=lessons, track_record=track_record_stats(db, user.id), llm_call=_capture_llm)
    assert lessons[0] in captured["system"] and "Lessons measured from your own resolved calls" in captured["system"]


def test_no_lesson_exceeds_the_cap():
    db = _memory_db()
    user = _user(db)
    sleeve = _sleeve(db, user)
    strat = _strategy(db, user, sleeve)
    _calls(db, user, sleeve, 40, _noise(1, 0.03, -0.04))
    reflect_on_cycle(db, strat, now=NOW)
    assert db.query(StrategyLesson).filter(StrategyLesson.active.is_(True)).count() <= MAX_ACTIVE_LESSONS


def test_review_tool_results_are_clipped_and_a_400_names_its_reason():
    import httpx
    import pytest

    from app.decision.llm_portfolio import review

    clipped = review._clip_tool_result({"blob": "x" * 20000})
    assert len(clipped) < review._MAX_TOOL_RESULT_CHARS + 100 and "cut" in clipped
    assert review._clip_tool_result({"a": 1}) == '{"a": 1}'

    def fake_post(url, json=None, timeout=None, **_kw):
        return httpx.Response(400, text="request (9000 tokens) exceeds the available context size", request=httpx.Request("POST", url))

    original = httpx.post
    httpx.post = fake_post
    try:
        with pytest.raises(httpx.HTTPStatusError, match="exceeds the available context size"):
            review._post_completion("http://x", {"model": "m"}, None, httpx.Timeout(1.0), {}, None)
    finally:
        httpx.post = original


def test_the_lessons_feed_lists_a_lesson_without_cited_evidence_as_not_in_use():
    from app.interface.api.advisor import evolution_status

    db = _memory_db()
    user = _user(db)
    strat = _strategy(db, user, _sleeve(db, user))
    for text, tags in (("old free-text lesson", {"signals": ["buy"]}), ("checked lesson", {"stat": "buys", "verdict": "working", "n": 30})):
        db.add(StrategyLesson(user_id=user.id, strategy_id=strat.id, lesson_text=text, tags_json=tags, rank=1.0, active=True))
    db.commit()
    out = {row["text"]: row for row in evolution_status(db=db, user=user)["lessons"]}
    assert out["old free-text lesson"]["active"] is False
    assert out["checked lesson"]["active"] is True and out["checked lesson"]["strategy_role"] == "champion"


def test_the_legacy_sleeve_mandate_matches_the_cycles():
    from app.decision.advisor import reflection
    from app.decision.advisor.cycle import ADVISOR_MANDATE

    assert reflection._LEGACY_ADVISOR_MANDATE == ADVISOR_MANDATE


def test_one_weak_spot_is_one_lesson_not_three_overlapping_ones():
    db = _memory_db()
    user = _user(db)
    sleeve = _sleeve(db, user)
    _strategy(db, user, sleeve)
    # every call is a buy at 70 % confidence: buys and 60 %+ confidence are the same calls
    _calls(db, user, sleeve, 60, _noise(1, 0.02, -0.04), direction="buy", conf=0.7)
    findings = forecast_findings(lineage_predictions(db, user.id))
    assert len(findings) == 1


def test_a_refuted_lesson_is_not_re_adopted_while_the_pooled_aggregate_still_clears():
    db = _memory_db()
    user = _user(db)
    sleeve = _sleeve(db, user)
    strat = _strategy(db, user, sleeve)
    _calls(db, user, sleeve, 80, _noise(1, 0.02, -0.05), days_ago=40)
    reflect_on_cycle(db, strat, now=NOW - timedelta(days=20))
    _calls(db, user, sleeve, 12, 0.10, days_ago=5, symbol_prefix="L")
    for _ in range(2):  # the same cycle and the next one
        reflect_on_cycle(db, strat, now=NOW)
        db.commit()
        living = db.query(StrategyLesson).filter(StrategyLesson.active.is_(True)).all()
        assert not [r for r in living if r.tags_json.get("stat") == "buys"]
    refuted = [r for r in db.query(StrategyLesson).all() if r.tags_json.get("status") == "refuted"]
    assert refuted
