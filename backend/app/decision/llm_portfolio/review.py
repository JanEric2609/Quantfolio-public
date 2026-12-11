"""Weekly mandate review with bounded tool loop and deterministic gates."""

from __future__ import annotations

import asyncio
import json
import sys
import time

import logging
from datetime import UTC, datetime
from decimal import ROUND_DOWN, Decimal
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.foundation.models.entities import (
    LlmAdviceCard,
    LlmPortfolioDecision,
    PaperHolding,
    PaperTrade,
)
from app.foundation.llm.structured import (
    STRUCTURED_JSON_SAMPLING,
    build_retry_messages,
    parse_structured_completion,
    unusable_reason,
)
from app.foundation.llm.audit import audit_completion
from app.foundation.settings import llm_auth_headers, resolve_llm_base_url, resolve_llm_model

logger = logging.getLogger(__name__)

# Was 5: every pass through the loop below — a tool call, a JSON-format
# retry, or an invalid-action nudge — consumes one, and the model was never
# told how many remained. That silently exhausted the budget on ordinary
# tool exploration and landed on fallback_hold with no decision at all.
# Raised for headroom; the remaining-turns reminder injected into each loop
# message is what actually gets the model to commit before running out.
_MAX_TOOL_CALLS = 8
# Completion budget of one review turn, and the most characters of one tool result put back in the
# prompt (a full fundamentals record is tens of thousands of characters; eight of them overflow the
# model's context window).
_REVIEW_COMPLETION_TOKENS = 2048
_MAX_TOOL_RESULT_CHARS = 3000


def _clip_tool_result(result: Any) -> str:
    text = json.dumps(result, default=str)
    if len(text) <= _MAX_TOOL_RESULT_CHARS:
        return text
    return text[:_MAX_TOOL_RESULT_CHARS] + f' … [cut: {len(text) - _MAX_TOOL_RESULT_CHARS} more characters]'


_MAX_JSON_RETRIES = 2

# Completion budget for a prose caller. Structured-JSON callers should size
# their own budget from the answer they actually need: llama-server is started
# with ``--no-context-shift``, so prompt + completion has to fit inside
# ``--ctx-size`` (32768) or generation is cut mid-token-stream. Under a grammar
# a cut completion is unparseable JSON, which is indistinguishable from a model
# that ignored the schema unless ``finish_reason`` is inspected.
DEFAULT_MAX_TOKENS = 8192

# Only actions the trade executor below can act on. Anything else ("rebalance",
# "reduce", …) would previously persist as status="completed" while silently
# creating no trade.
_ALLOWED_ACTIONS = {"buy", "sell", "hold"}

_TOOL_NAMES = ("get_quote", "get_history_stats", "get_etf_profile", "get_discover_shortlist")

# Same defense as advisor/llm_decision.py's MAX_THESIS_CHARS: a grammar bounds
# structure but not string-field termination, so an unbounded thesis can run
# to the completion budget and leave the JSON unclosed. Kept as its own
# constant (not imported from advisor) — advisor and llm_portfolio are both
# decision-loop packages and import-linter forbids member-to-member imports
# between them.
_MANDATE_MAX_THESIS_CHARS = 320
_MANDATE_MAX_ARRAY_ITEMS = 5
_MANDATE_MAX_ITEM_CHARS = 200

# Grammar-constrains each turn's reply to exactly the two shapes the prompt
# protocol (context.py:_PROMPT_PROTOCOL) describes: a tool call or the final
# decision. Prompt-only JSON (asking nicely, then regex-sanitizing the
# response) was what produced the ~32% of mandate reviews that landed on
# fallback_hold with no trade — the same failure class advisor/llm_decision.py
# closed for the advisor loop's own decision step. ``additionalProperties:
# False`` on each branch is what makes the two shapes mutually exclusive in
# the compiled grammar instead of degenerating into "any object with either
# key". Bounds are deliberately generous but finite: unbounded arrays/strings
# are exactly where a grammar stops constraining anything (every repeated
# token is still legal JSON), so a still-legal-but-runaway completion can
# exhaust the token budget and leave the object unclosed.
_MANDATE_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "oneOf": [
        {
            "type": "object",
            "properties": {
                "tool": {"type": "string", "enum": list(_TOOL_NAMES)},
                "args": {"type": "object"},
            },
            "required": ["tool"],
            "additionalProperties": False,
        },
        {
            "type": "object",
            "properties": {
                "decision": {
                    "type": "object",
                    "properties": {
                        "thesis": {
                            "type": "string",
                            "minLength": 8,
                            "maxLength": _MANDATE_MAX_THESIS_CHARS,
                        },
                        "action": {"type": "string", "enum": sorted(_ALLOWED_ACTIONS)},
                        "ticker": {"type": "string"},
                        "quantity": {"type": "number", "minimum": 0},
                        "alternatives_considered": {
                            "type": "array",
                            "maxItems": _MANDATE_MAX_ARRAY_ITEMS,
                            "items": {
                                "type": "object",
                                "properties": {
                                    "ticker": {"type": "string"},
                                    "why_rejected": {
                                        "type": "string",
                                        "maxLength": _MANDATE_MAX_ITEM_CHARS,
                                    },
                                },
                            },
                        },
                        "key_risks": {
                            "type": "array",
                            "maxItems": _MANDATE_MAX_ARRAY_ITEMS,
                            "items": {"type": "string", "maxLength": _MANDATE_MAX_ITEM_CHARS},
                        },
                        "expectation": {
                            "type": "object",
                            "properties": {
                                "metric": {
                                    "type": "string",
                                    "enum": [
                                        "abs_return_pct",
                                        "benchmark_excess_pct",
                                        "max_drawdown_pct",
                                    ],
                                },
                                "direction": {"type": "string", "enum": ["increase", "decrease"]},
                                "magnitude": {"type": "number"},
                                "horizon_weeks": {"type": "integer", "minimum": 1, "maximum": 12},
                                "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                            },
                            "required": [
                                "metric", "direction", "magnitude", "horizon_weeks", "confidence",
                            ],
                        },
                    },
                    "required": ["thesis", "action", "ticker", "quantity"],
                },
            },
            "required": ["decision"],
            "additionalProperties": False,
        },
    ],
}

# One correction retry (echoing the rejected completion back, per
# build_retry_messages) before a run of unparseable JSON gives up on the
# review entirely — this is a hard stop independent of the tool-call turn
# budget, so a broken completion doesn't quietly eat turns meant for tool
# exploration before landing on the same fallback anyway.
_JSON_PARSE_MAX_CONSECUTIVE_RETRIES = 1

# How much of a review_failed completion is persisted onto the decision row's
# `error` column. Before this, an unparseable completion was discarded the
# moment fallback_hold was chosen, so a later audit of "why do reviews fail"
# had no sample to look at — this is what makes that sample exist going
# forward.
_RAW_RESPONSE_LOG_CHARS = 2000


def _strip_reasoning(text: str) -> str:
    """Remove a leading ``<think>…</think>`` block from a model response.

    Reasoning models emit the block before any answer content. When thinking is
    correctly disabled this is a no-op; when a server build ignores the switch
    it keeps schema-constrained callers working instead of failing to parse.
    """
    if "<think>" not in text:
        return text.strip()
    head, _, tail = text.partition("</think>")
    if not _:
        # Unterminated block: the whole completion was reasoning, nothing usable.
        return ""
    if "<think>" in head:
        return tail.strip()
    return text.strip()


def _local_llm_sync(
    db: Session,
    messages: list[dict[str, str]],
    timeout_s: float = 120.0,
    json_schema: dict[str, Any] | None = None,
    sampling: dict[str, Any] | None = None,
    *,
    max_tokens: int | None = None,
    telemetry: dict[str, Any] | None = None,
) -> str:
    """Call the local LLM via its OpenAI-compatible HTTP endpoint (synchronous).

    Args:
        db: Active session (resolves the endpoint and model).
        messages: Chat messages.
        timeout_s: Read timeout; the connect timeout stays short so an
            unreachable endpoint fails in seconds.
        json_schema: When given, constrains generation to this JSON schema via
            llama.cpp's grammar-based sampling, so the response *cannot* be
            malformed. Prompt-only JSON was what broke the advisor decision
            step. Falls back to an unconstrained call if the server rejects
            the field, so a server that predates schema support still works.

            The constraint is best-effort by nature: llama-server *fails open*
            when a schema converts to a grammar it then cannot parse — it logs
            ``failed to parse grammar`` and returns 200 with unconstrained
            text (ggml-org/llama.cpp#19051), and the same happens when the
            grammar exceeds its repetition threshold (#21228). So callers must
            still validate, and ``telemetry`` is how they tell "the model
            ignored the schema" apart from "the completion was cut off".
        sampling: Per-call overrides for the decoding parameters. Callers that
            want a decision rather than prose pass Qwen's published preset
            here; the prose callers keep the near-greedy default deliberately.
        max_tokens: Completion budget. Defaults to ``DEFAULT_MAX_TOKENS``;
            structured callers should pass a figure sized to their schema so
            prompt + completion cannot overrun the server's context window.
        telemetry: Optional sink filled with what the response says about
            itself — ``finish_reason``, token usage, whether the schema was
            dropped, whether the content arrived on ``reasoning_content``.
            Without it a truncated completion is silently reported by the
            caller as "not valid JSON", which points at the prompt instead of
            at the token budget.
    """
    base_url = resolve_llm_base_url(db)
    model = resolve_llm_model(db)
    budget = int(max_tokens) if max_tokens else DEFAULT_MAX_TOKENS

    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": 0.2,
        "max_tokens": budget,
        # Qwen3 burns the token budget on hidden <think> tokens before
        # emitting any content unless reasoning is explicitly disabled.
        #
        # llama-server does NOT implement the OpenAI `reasoning_effort`
        # field — an unknown key is ignored, which is why the earlier
        # `reasoning: false` / `enable_reasoning: false` attempts silently
        # did nothing. The template kwarg below is the request-level knob
        # llama-server actually honours; the `--reasoning-budget 0` server
        # flag is the belt to this braces.
        "chat_template_kwargs": {"enable_thinking": False},
        # The server is started with ``--presence-penalty 1.5``; this neutralises
        # it for every caller, and a caller re-raises it via ``sampling``.
        #
        # The reasoning this default was originally given — that under a grammar
        # the penalty can only move probability across the enums and the numbers,
        # i.e. the answer itself — is wrong. The penalty applies inside string
        # fields too, and an unbounded string is exactly where a grammar stops
        # constraining anything: every repeated token is still legal JSON. So
        # zeroing it removes the only sampler discouraging a runaway thesis.
        # ``DECISION_SAMPLING`` restores Qwen's published 1.5 for that reason.
        #
        # It stays 0.0 by default because the prose callers are deliberately
        # near-greedy and none of them has shown this failure.
        "presence_penalty": 0.0,
    }
    if sampling:
        payload.update(sampling)
    if json_schema is not None:
        # llama.cpp accepts the schema nested under a json_object response
        # format; this shape is the one its OpenAI-compatible handler has
        # supported longest.
        payload["response_format"] = {"type": "json_object", "schema": json_schema}

    if telemetry is not None:
        telemetry.update(
            {
                "max_tokens": budget,
                "schema_constrained": json_schema is not None,
                "schema_dropped": False,
            }
        )

    timeout = httpx.Timeout(timeout_s, connect=5.0)
    auth = llm_auth_headers(db)
    auth_kwargs: dict[str, Any] = {"headers": auth} if auth else {}
    # Who asked: the calling module, for the audit row (plan 2026-10-14, M7).
    caller = str(sys._getframe(1).f_globals.get("__name__", "unknown"))
    started = time.monotonic()
    sink: dict[str, Any] = telemetry if telemetry is not None else {}
    try:
        stripped = _post_completion(base_url, payload, json_schema, timeout, auth_kwargs, sink)
    except Exception as exc:
        audit_completion(
            db, backend="local_llama", model=model, caller=caller, messages=messages, sampling=payload,
            tokens_in=None, tokens_out=None, latency_ms=(time.monotonic() - started) * 1000,
            outcome=f"error:{type(exc).__name__}",
        )
        raise
    info = sink
    outcome = "truncated" if info.get("truncated") else ("schema_dropped" if info.get("schema_dropped") else "ok")
    audit_completion(
        db, backend="local_llama", model=model, caller=caller, messages=messages, sampling=payload,
        tokens_in=info.get("prompt_tokens"), tokens_out=info.get("completion_tokens"),
        latency_ms=(time.monotonic() - started) * 1000, outcome=outcome, response_text=stripped,
        extra={"finish_reason": info.get("finish_reason"), "schema_constrained": json_schema is not None},
    )
    return stripped


def _post_completion(
    base_url: str,
    payload: dict[str, Any],
    json_schema: dict[str, Any] | None,
    timeout: httpx.Timeout,
    auth_kwargs: dict[str, Any],
    telemetry: dict[str, Any] | None,
) -> str:
    """POST one chat completion; the response text with reasoning stripped."""
    response = httpx.post(f"{base_url}/chat/completions", json=payload, timeout=timeout, **auth_kwargs)
    if json_schema is not None and response.status_code in range(400, 500):
        logger.warning(
            "LLM rejected schema-constrained request (%s); retrying unconstrained: %s",
            response.status_code,
            response.text[:200],
        )
        if telemetry is not None:
            telemetry["schema_dropped"] = True
            telemetry["schema_reject_status"] = response.status_code
            telemetry["schema_reject_body"] = response.text[:300]
        # Build a fresh body rather than mutating the one already sent — the
        # original must stay intact for logging and for anything holding it.
        unconstrained = {k: v for k, v in payload.items() if k != "response_format"}
        response = httpx.post(f"{base_url}/chat/completions", json=unconstrained, timeout=timeout, **auth_kwargs)

    if response.status_code >= 400:
        # ``raise_for_status`` alone says only "400 Bad Request"; the server's body says why (for
        # llama.cpp usually "the request exceeds the available context size"), and that is
        # what the journal row should show (Mandate A review of 2026-12-08).
        raise httpx.HTTPStatusError(
            f"HTTP {response.status_code}: {response.text[:240].strip()}",
            request=getattr(response, "request", None) or httpx.Request("POST", "local-llm"), response=response,
        )
    data = response.json()
    choice = data["choices"][0]
    message = choice.get("message") or {}
    content = message.get("content") or ""
    # Some builds surface reasoning on a separate field and leave content
    # empty; others inline a <think> block. Strip inline blocks so a caller
    # that only wants JSON is not defeated by a stray preamble.
    stripped = _strip_reasoning(content)
    reasoning = str(message.get("reasoning_content") or "")
    if not stripped and reasoning:
        # Content empty, answer parked on the reasoning field. Reading it is the
        # difference between a usable answer and a cycle recorded as "the model
        # returned nothing", and the caller validates it either way.
        stripped = _strip_reasoning(reasoning)
        if telemetry is not None:
            telemetry["used_reasoning_content"] = True

    if telemetry is not None:
        usage = data.get("usage") or {}
        finish_reason = choice.get("finish_reason")
        telemetry.update(
            {
                "finish_reason": finish_reason,
                # llama-server stops at the budget rather than shifting context
                # (--no-context-shift), so "length" means the JSON is a fragment.
                "truncated": finish_reason == "length",
                "prompt_tokens": usage.get("prompt_tokens"),
                "completion_tokens": usage.get("completion_tokens"),
                "total_tokens": usage.get("total_tokens"),
                "content_chars": len(stripped),
                "raw_content_chars": len(content),
                "reasoning_leak": "<think>" in content or "</think>" in content,
            }
        )
    return stripped


_TICKER_TOOLS = frozenset({"get_quote", "get_history_stats", "get_etf_profile"})


def _run_review_tool(db: Session, tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    """Execute a single review tool call."""
    if tool_name in _TICKER_TOOLS and not str(args.get("ticker") or "").strip():
        # The model sometimes calls a tool with no ticker; a blank symbol
        # would walk the whole provider chain (five failing HTTP calls,
        # ~10 s, Mandate A review of 2026-11-17).
        return {"error": f"{tool_name} needs a ticker"}
    if tool_name == "get_quote":
        from app.foundation.market import quote

        ticker = args.get("ticker", "")
        return quote(db, ticker)
    if tool_name == "get_history_stats":
        from app.foundation.market import history

        ticker = args.get("ticker", "")
        days = args.get("days", 252)
        hist = history(db, ticker, days=days)
        if not hist:
            return {"error": "No history available"}
        closes = [h["close"] for h in hist if h.get("close") is not None]
        if not closes:
            return {"error": "No close prices in history"}
        import statistics

        return {
            "count": len(closes),
            "mean": round(statistics.mean(closes), 4),
            "stdev": round(statistics.stdev(closes), 4) if len(closes) > 1 else 0.0,
            "latest": closes[-1],
        }
    if tool_name == "get_etf_profile":
        from app.foundation.market import fundamentals

        ticker = args.get("ticker", "")
        return fundamentals(db, ticker)
    if tool_name == "get_discover_shortlist":
        from app.decision.llm_portfolio.shortlist import shortlist_dicts

        return {"candidates": shortlist_dicts(db, limit=int(args.get("limit", 10) or 10))}
    return {"error": f"Unknown tool: {tool_name}"}


def _run_council_advisory(db: Session, portfolio: Any, mandate: str) -> dict[str, Any] | None:
    """Run the Multi-Agent Council for advisory context (not a decision).

    Returns the council's ``CouncilResult`` as a dict, or ``None`` on any
    failure — a slow/unreachable LLM endpoint must never block the review,
    it only means the review proceeds without this extra context, exactly as
    it always has. Individual agent failures are already absorbed inside the
    orchestrator (each failing agent degrades to an empty report); this catch
    only needs to guard against total failure (e.g. LLM endpoint down).
    """
    try:
        from app.decision.llm_portfolio.agents import CouncilOrchestrator, create_default_config
        from app.decision.llm_portfolio.council_context import build_council_context
        from app.decision.llm_portfolio.context import _build_system_prompt

        base_url = resolve_llm_base_url(db)
        model = resolve_llm_model(db)
        strategy_prompt = _build_system_prompt(mandate)
        council_context = build_council_context(db, portfolio, strategy_prompt=strategy_prompt)

        config = create_default_config(portfolio.id, strategy_prompt, base_url, model)
        orchestrator = CouncilOrchestrator(
            config.model_copy(),  # analyst
            config.model_copy(),  # risk
            config.model_copy(),  # macro
            config.model_copy(),  # portfolio manager
        )
        result = asyncio.run(orchestrator.run_council(**council_context))
        return result.model_dump(mode="json")
    except Exception as exc:
        logger.warning("Council advisory run failed for mandate %s: %s", mandate, exc)
        return None


def _resolve_isin(db: Session, ticker: str) -> str | None:
    """Resolve an ISIN for a ticker that is not currently held.

    Without this, new-position buys reach the TRADEABILITY gate with
    isin=None and are rejected for any non-EU-suffixed symbol.
    """
    from app.foundation.asset_lookup import local_isin_for_ticker

    # US names never held have no stored ISIN (Discover stores them without
    # one): NEM, Mandate B's buy of 2026-10-23.
    return local_isin_for_ticker(db, ticker) or _yfinance_isin(ticker)


def _yfinance_isin(ticker: str) -> str | None:
    """yfinance's ISIN for *ticker* when its check digit holds, else None."""
    from app.foundation.security_master import valid_isin

    try:
        import yfinance as yf

        value = yf.Ticker(ticker).isin
    except Exception:  # noqa: BLE001 - network / provider failure: no ISIN
        logger.debug("yfinance isin lookup failed", exc_info=True)
        return None
    return value if valid_isin(value) else None




def _book_values(db: Session, portfolio: Any) -> tuple[dict[str, tuple[float, str | None]], float]:
    """``ticker -> (EUR value, asset_type)`` for every holding, and cash.

    Valued at the EUR quote, else the average buy price, so a holding never
    drops out of the denominator.
    """
    from app.decision.paper_portfolio import paper_quote_eur
    from app.foundation.paper_cash import paper_cash_balance

    book: dict[str, tuple[float, str | None]] = {}
    for h in db.query(PaperHolding).filter(PaperHolding.portfolio_id == portfolio.id).all():
        if not h.ticker:
            continue
        price = paper_quote_eur(db, h.ticker).get("price") or h.avg_buy_price or 0
        book[h.ticker.upper()] = (float(h.quantity or 0) * float(price), h.asset_type)
    return book, float(paper_cash_balance(portfolio, db))


def _clip_buy_to_cash(db: Session, portfolio: Any, quantity: Decimal, price: Decimal) -> Decimal:
    """*quantity*, or the most units the sleeve's cash pays for (fee included) when it is less.

    The model sizes its buy itself and has overshot the cash: 176 EUNL.DE
    (EUR 22,366) against EUR 13,290 on 2026-11-17, and CASH_SUFFICIENCY then
    rejected the whole buy, leaving the sleeve 36 % cash for another week.
    Clipped like a sell is clipped by its cap. Whole units stay whole; the
    same 6-decimal precision as :func:`_deploy_cash` otherwise. Returns
    *quantity* unchanged when it fits or nothing fits (the gate then
    explains the rejection).
    """
    from app.foundation.paper_cash import paper_cash_balance

    if price <= 0 or quantity <= 0:
        return quantity
    cash = paper_cash_balance(portfolio, db)
    # The Scalable order fee is at most 0.99 EUR: keep one euro back for it.
    budget = cash - Decimal("1")
    if quantity * price <= budget or budget <= 0:
        return quantity
    step = Decimal("1") if quantity == quantity.to_integral_value() else Decimal("0.000001")
    clipped = (budget / price).quantize(step, rounding=ROUND_DOWN)
    return clipped if clipped > 0 else quantity


def _deploy_cash(
    db: Session,
    user_id: str,
    portfolio: Any,
    mandate: str,
    mandate_config: dict[str, Any],
) -> dict[str, Any] | None:
    """Deterministic core-ETF buy when the model holds with too much cash (D6).

    Runs only when cash is above ``DEPLOY_CASH_ABOVE_PCT`` of NAV and ETF
    weight is under ``min_etf_pct``; buys the core ETF up to that floor,
    through the same buy gates and ``execute_trade`` as a model buy. Returns
    ``{"gate_result", "trade_id", "ticker", "quantity"}`` or ``None`` when
    nothing is due.
    """
    from app.decision.llm_portfolio.assessment import DEPLOY_CASH_ABOVE_PCT, core_etf_ticker
    from app.decision.llm_portfolio.gates import check_buy_gates
    from app.decision.paper_portfolio import execute_trade, paper_order_fee, paper_quote_eur

    book, cash = _book_values(db, portfolio)
    nav = sum(v for v, _ in book.values()) + cash
    if nav <= 0 or cash / nav <= DEPLOY_CASH_ABOVE_PCT:
        return None
    min_etf = float(mandate_config.get("min_etf_pct", 0.30))
    etf_value = sum(v for v, t in book.values() if (t or "").lower() == "etf")
    gap = min_etf * nav - etf_value
    if gap <= 0:
        return None
    ticker = core_etf_ticker(db)
    pq = paper_quote_eur(db, ticker)
    eur = None if pq.get("stale") else pq.get("price")
    if not eur or eur <= 0:
        return {"gate_result": {"passed": False, "checks": [], "reason": f"No EUR price for {ticker}"},
                "trade_id": None, "ticker": ticker, "quantity": 0.0}
    price = Decimal(str(eur))
    # Leave room for the order fee inside the cash that is there.
    notional = min(gap, cash - 1.0)
    quantity = (Decimal(str(max(notional, 0.0))) / price).quantize(Decimal("0.000001"), rounding="ROUND_DOWN")
    if quantity <= 0:
        return None
    isin = _resolve_isin(db, ticker)
    gate_result = check_buy_gates(db, user_id, mandate_config, ticker, isin, quantity, price, mandate=mandate)
    if not gate_result["passed"]:
        return {"gate_result": gate_result, "trade_id": None, "ticker": ticker, "quantity": float(quantity)}
    fee = paper_order_fee(db, ticker, float(quantity * price), isin=isin)
    try:
        booked = execute_trade(
            db, portfolio.id, ticker, "buy", float(quantity), float(price), confidence=None,
            rationale=(f"Deterministic cash deployment: cash {cash / nav:.0%} of NAV, ETF weight "
                       f"{etf_value / nav:.0%} under the {min_etf:.0%} floor; core ETF bought up to it."),
            fee=fee,
            isin=isin,
        )
    except ValueError as exc:
        return {"gate_result": {**gate_result, "passed": False, "reason": f"Core buy not executed: {exc}"},
                "trade_id": None, "ticker": ticker, "quantity": float(quantity)}
    return {"gate_result": {**gate_result, "reason": "Deterministic core ETF buy (deploy cash)"},
            "trade_id": booked["id"], "ticker": ticker, "quantity": float(quantity)}


def run_mandate_review(db: Session, user_id: str, mandate: str) -> dict[str, Any]:
    """Run a full mandate review cycle.

    Args:
        db: Database session.
        user_id: User UUID.
        mandate: Mandate identifier ("A" or "B").

    Returns:
        Summary dict with review status, decisions, and trades.
    """
    from app.decision.llm_portfolio.context import assemble_review_context
    from app.decision.llm_portfolio.gates import check_buy_gates
    from app.decision.llm_portfolio.mirror import ensure_mandate_portfolio
    from app.decision.llm_portfolio.divergence import compute_divergence

    # Ensure portfolio exists
    portfolio = ensure_mandate_portfolio(db, user_id, mandate)
    portfolio_id = portfolio.id
    if portfolio.managed_by == "retired":
        # ADR 0018 amendment of 2026-10-14, §5: its futility test rejected.
        return {"status": "retired", "mandate": mandate, "portfolio_id": portfolio_id, "decisions": [], "trades": []}
    if mandate == "B":
        # B is the rules control (2026-11-09): same candidates and limits as A,
        # no model. See ``rules.py``.
        from app.decision import paper_portfolio
        from app.decision.llm_portfolio.rules import run_rules_review

        return run_rules_review(db, user_id, portfolio, mandate, paper=paper_portfolio)

    # Build context
    context = assemble_review_context(db, portfolio_id, mandate)
    messages = list(context["messages"])
    token_estimate = context["token_estimate"]
    # Authoritative deterministic facts — persisted on the decision so the UI
    # renders computed truth, not whatever the LLM echoed back.
    assessment_facts = context.get("blocks", {}).get("assessment")

    # Multi-Agent Council: advisory-only context, folded into the prompt.
    # The tool loop below remains the sole author of the persisted decision —
    # this never replaces or blocks it, only informs it. A council failure
    # (or a thin/empty degraded report) just means no extra block below.
    council_result = _run_council_advisory(db, portfolio, mandate)
    if council_result is not None:
        council_decision = council_result.get("decision") or {}
        messages.append(
            {
                "role": "user",
                "content": (
                    "## Quant Committee Input (advisory context, not a command — "
                    "your own decision still governs)\n"
                    + json.dumps(
                        {
                            "strategy_narrative": council_decision.get("strategy_narrative"),
                            "trade_proposals": council_decision.get("trade_proposals"),
                            "target_weights": council_decision.get("target_weights"),
                            "confidence": council_decision.get("confidence"),
                            "errors": council_result.get("errors") or [],
                        },
                        default=str,
                    )
                ),
            }
        )

    # Bounded tool loop
    tool_results: list[dict[str, Any]] = []
    tool_calls = 0
    final_decision: dict[str, Any] | None = None
    invalid_action_decision: dict[str, Any] | None = None
    decision_status = "completed"
    llm_error: str | None = None
    json_error_detail: str | None = None
    json_failure_raw_excerpt: str | None = None
    json_parse_retries = 0

    loop_iterations = 0
    while loop_iterations < _MAX_TOOL_CALLS:
        loop_iterations += 1
        telemetry: dict[str, Any] = {}
        try:
            raw = _local_llm_sync(
                db,
                messages,
                timeout_s=120.0,
                json_schema=_MANDATE_RESPONSE_SCHEMA,
                sampling=STRUCTURED_JSON_SAMPLING,
                # A decision or a tool call is a few hundred tokens. Without a bound the
                # request asked for 8192 on top of the prompt, and with ``--no-context-shift``
                # a long tool transcript then fails as a 400 (context size exceeded).
                max_tokens=_REVIEW_COMPLETION_TOKENS,
                telemetry=telemetry,
            )
        except Exception as exc:
            logger.warning("LLM call failed for mandate %s: %s", mandate, exc)
            llm_error = str(exc)
            break

        parsed, _how = parse_structured_completion(raw, array_key="key_risks")
        if parsed is None:
            json_parse_retries += 1
            if json_parse_retries > _JSON_PARSE_MAX_CONSECUTIVE_RETRIES:
                json_error_detail = unusable_reason(raw, telemetry)
                json_failure_raw_excerpt = raw.strip()[:_RAW_RESPONSE_LOG_CHARS]
                logger.warning(
                    "Mandate %s: unparseable JSON after %d retries: %s",
                    mandate, json_parse_retries - 1, json_error_detail,
                )
                break
            messages = build_retry_messages(
                messages,
                raw,
                "That reply was not valid JSON. Reply with EITHER a tool call "
                "JSON or the final decision JSON, matching the schema exactly — "
                "no markdown, no commentary outside the JSON object.",
            )
            continue
        json_parse_retries = 0

        if "decision" in parsed:
            candidate = parsed["decision"]
            candidate_action = (
                str(candidate.get("action", "")).lower() if isinstance(candidate, dict) else ""
            )
            if isinstance(candidate, dict) and candidate_action not in _ALLOWED_ACTIONS:
                # Non-schema action ("rebalance", …): nudge once per loop
                # iteration instead of accepting a decision no trade can follow.
                invalid_action_decision = candidate
                messages.append({"role": "assistant", "content": raw})
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            f'"{candidate_action}" is not a valid action. The action must be exactly '
                            "one of: buy, sell, hold. To rebalance, pick the single most impactful "
                            "buy or sell for this review. Please return corrected decision JSON."
                        ),
                    }
                )
                continue
            final_decision = candidate
            break

        if "tool" in parsed:
            tool_calls += 1
            tool_name = parsed["tool"]
            tool_args = parsed.get("args", {})
            try:
                result = _run_review_tool(db, tool_name, tool_args)
            except Exception as exc:
                result = {"error": str(exc)}
                logger.warning("Tool %s failed for mandate %s: %s", tool_name, mandate, exc)
            tool_results.append({"tool": tool_name, "result": result})
            messages.append({"role": "assistant", "content": raw})
            remaining = _MAX_TOOL_CALLS - loop_iterations
            budget_note = (
                f" {remaining} turn(s) remain before this review defaults to a hold "
                "with no trade — reply with the final decision JSON once you have "
                "enough information, rather than continuing to explore."
                if remaining <= 3
                else ""
            )
            messages.append(
                {
                    "role": "user",
                    "content": (
                        f"Tool result for {tool_name}: {_clip_tool_result(result)}"
                        f"{budget_note}"
                    ),
                }
            )
            continue

        messages.append(
            {
                "role": "user",
                "content": "Unrecognised response. Please return either a tool call or the decision JSON.",
            }
        )

    # Fallback if no decision — record honestly instead of masquerading as a
    # completed review, so the journal and UI can distinguish an outage from
    # a genuine hold decision.
    if final_decision is None and invalid_action_decision is not None and llm_error is None:
        # The LLM did decide, but with an action the executor cannot act on
        # and never corrected it. Persist honestly: keep its thesis, hold.
        decision_status = "invalid_action"
        bad_action = str(invalid_action_decision.get("action", "?"))
        llm_error = (
            f"LLM returned non-schema action '{bad_action}' and did not correct it; "
            "held instead (allowed: buy, sell, hold)."
        )
        final_decision = {
            **invalid_action_decision,
            "action": "hold",
            "quantity": 0,
        }

    if final_decision is None:
        if json_error_detail is not None:
            # Distinct from fallback_hold: the model never produced parseable
            # JSON even under the grammar constraint plus one correction
            # retry, rather than running out of tool-call turns while
            # otherwise cooperating. The raw excerpt lands in `error` (below)
            # since today nothing else persists a failing completion —
            # without it, this failure mode can't be sampled or replayed later.
            decision_status = "review_failed"
            llm_error = json_error_detail
            if json_failure_raw_excerpt:
                llm_error = f"{json_error_detail} | raw completion: {json_failure_raw_excerpt}"
            fallback_thesis = (
                f"LLM produced unparseable JSON even after a grammar-constrained "
                f"retry — no decision was made; holding by default. ({json_error_detail})"
            )
        elif llm_error is not None:
            decision_status = "llm_unavailable"
            fallback_thesis = f"LLM endpoint unreachable — no decision was made; holding by default. ({llm_error})"
        else:
            decision_status = "fallback_hold"
            fallback_thesis = "Max tool calls exceeded without a decision; holding by default."
        final_decision = {
            "action": "hold",
            "ticker": "",
            "quantity": 0,
            "thesis": fallback_thesis,
            "expected_outcome": "Maintain current allocation.",
            "confidence": 0.0,
        }

    # Validate / coerce decision shape
    for _ in range(_MAX_JSON_RETRIES):
        if isinstance(final_decision, dict) and "action" in final_decision:
            break
        # Ask LLM to fix shape
        messages.append(
            {
                "role": "user",
                "content": (
                    "Decision JSON must include keys: action, ticker, quantity, thesis, "
                    "key_risks, alternatives_considered, expectation. Please return corrected JSON."
                ),
            }
        )
        try:
            raw = _local_llm_sync(
                db,
                messages,
                timeout_s=120.0,
                json_schema=_MANDATE_RESPONSE_SCHEMA,
                sampling=STRUCTURED_JSON_SAMPLING,
                max_tokens=_REVIEW_COMPLETION_TOKENS,
            )
            parsed, _how = parse_structured_completion(raw, array_key="key_risks")
            if parsed and "decision" in parsed:
                final_decision = parsed["decision"]
        except Exception as exc:
            logger.warning("Decision retry failed: %s", exc)
            break

    if not isinstance(final_decision, dict) or "action" not in final_decision:
        decision_status = "fallback_hold"
        final_decision = {
            "action": "hold",
            "ticker": "",
            "quantity": 0,
            "thesis": "Decision shape invalid after retries; holding by default.",
            "expected_outcome": "Maintain current allocation.",
            "confidence": 0.0,
        }

    assert final_decision is not None

    action = str(final_decision.get("action", "hold")).lower()
    ticker = str(final_decision.get("ticker", "")).upper()
    quantity_dec = Decimal(str(final_decision.get("quantity", 0)))
    thesis = str(final_decision.get("thesis", ""))
    # The schema asks for confidence inside ``expectation``; reading only the
    # top level stored 0 for every review (prod, 18 of 18 rows).
    raw_conf = final_decision.get("confidence")
    if raw_conf is None and isinstance(final_decision.get("expectation"), dict):
        raw_conf = final_decision["expectation"].get("confidence")
    try:
        confidence = min(max(float(raw_conf), 0.0), 1.0) if raw_conf is not None else 0.0
    except (TypeError, ValueError):
        confidence = 0.0

    # Run gates for buys
    gate_result: dict[str, Any] | None = None
    trade_created = False
    trade = None
    if action == "buy" and ticker and quantity_dec > 0:
        # Resolve ISIN for ticker (best effort)
        holding = (
            db.query(PaperHolding)
            .filter(PaperHolding.portfolio_id == portfolio_id, PaperHolding.ticker == ticker)
            .one_or_none()
        )
        isin = holding.isin if holding else None
        if isin is None:
            isin = _resolve_isin(db, ticker)

        # Need a price for gates; try quote
        price = Decimal("0")
        from app.decision.paper_portfolio import paper_quote_eur

        # The book is in EUR: a quote without an exchange rate is no price.
        pq = paper_quote_eur(db, ticker)
        eur = None if pq.get("stale") else pq["price"]
        if not eur or eur <= 0:
            logger.warning("No current EUR price for %s; skipping buy gates.", ticker)
            gate_result = {
                "passed": False,
                "checks": [],
                "reason": f"No EUR price for {ticker}",
            }
        else:
            price = Decimal(str(eur))
            clipped = _clip_buy_to_cash(db, portfolio, quantity_dec, price)
            if clipped < quantity_dec:
                logger.info(
                    "Buy of %s clipped from %s to %s units to fit the sleeve's cash", ticker, quantity_dec, clipped,
                )
                thesis = f"{thesis} [Quantity clipped from {quantity_dec} to {clipped} units to fit the cash.]"
                quantity_dec = clipped

        mandate_config = json.loads(portfolio.mandate_config_json or "{}")
        if gate_result is None:
            gate_result = check_buy_gates(
                db,
                user_id,
                mandate_config,
                ticker,
                isin,
                quantity_dec,
                price,
                mandate=mandate,
            )

        if gate_result["passed"]:
            # Same path as every other paper sleeve: execute_trade checks cash
            # (trades, fees, dividends), books the Scalable order fee and
            # upserts the holding.
            from app.decision.paper_portfolio import execute_trade, paper_order_fee

            fee = paper_order_fee(db, ticker, float(quantity_dec * price), isin=isin)
            try:
                booked = execute_trade(
                    db,
                    portfolio_id,
                    ticker,
                    "buy",
                    float(quantity_dec),
                    float(price),
                    confidence=confidence,
                    rationale=thesis,
                    fee=fee,
                    isin=isin,
                )
            except ValueError as exc:
                gate_result = {
                    "passed": False,
                    "checks": gate_result.get("checks", []),
                    "reason": f"Buy of {ticker} not executed: {exc}",
                }
                logger.info("Buy of %s rejected by the book: %s", ticker, exc)
            else:
                trade = db.get(PaperTrade, booked["id"])
                trade_created = True
        else:
            logger.info("Buy rejected by gates for %s: %s", ticker, gate_result["reason"])

    elif action == "sell" and ticker and quantity_dec > 0:
        holding = (
            db.query(PaperHolding)
            .filter(PaperHolding.portfolio_id == portfolio_id, PaperHolding.ticker == ticker)
            .one_or_none()
        )
        held_qty = (holding.quantity or Decimal("0")) if holding else Decimal("0")
        if holding is None or held_qty < quantity_dec:
            gate_result = {
                "passed": False,
                "checks": [],
                "reason": f"Cannot sell {ticker}: holding {held_qty} < requested {quantity_dec}",
            }
            logger.info(
                "Sell rejected for %s: insufficient holdings (%s < %s)",
                ticker,
                held_qty,
                quantity_dec,
            )
        else:
            # A sell is booked at the current EUR quote only. Falling back to
            # the average buy price would book a fill at a price nobody quoted.
            from app.decision.paper_portfolio import (
                execute_trade,
                paper_order_fee,
                paper_quote_eur,
            )

            pq = paper_quote_eur(db, ticker)
            eur = None if pq.get("stale") else pq["price"]
            if not eur or eur <= 0:
                gate_result = {
                    "passed": False,
                    "checks": [],
                    "reason": f"Sell of {ticker} skipped: no current EUR price",
                }
                logger.info("Sell of %s skipped: no current EUR price", ticker)
            else:
                from app.decision.llm_portfolio.gates import check_sell_gates
                from app.foundation.sell_caps import CUMULATIVE_SELL_WINDOW_DAYS, cumulative_sell_totals

                price = Decimal(str(eur))
                mandate_config = json.loads(portfolio.mandate_config_json or "{}")
                book, cash_now = _book_values(db, portfolio)
                sell_gate = check_sell_gates(
                    ticker=ticker,
                    quantity=quantity_dec,
                    price=price,
                    book=book,
                    cash=cash_now,
                    mandate_config=mandate_config,
                    cumulative_totals=cumulative_sell_totals(db, portfolio_id, CUMULATIVE_SELL_WINDOW_DAYS),
                )
                if not sell_gate["passed"]:
                    gate_result = {k: v for k, v in sell_gate.items() if k != "quantity"}
                    logger.info("Sell of %s rejected by gates: %s", ticker, sell_gate["reason"])
                else:
                    sell_qty = sell_gate["quantity"]
                    fee = paper_order_fee(
                        db, ticker, float(sell_qty * price), isin=holding.isin, name=holding.name, side="sell"
                    )
                    try:
                        booked = execute_trade(
                            db,
                            portfolio_id,
                            ticker,
                            "sell",
                            float(sell_qty),
                            float(price),
                            confidence=confidence,
                            rationale=thesis,
                            fee=fee,
                        )
                    except ValueError as exc:
                        gate_result = {
                            "passed": False,
                            "checks": sell_gate["checks"],
                            "reason": f"Sell of {ticker} not executed: {exc}",
                        }
                        logger.info("Sell of %s rejected by the book: %s", ticker, exc)
                    else:
                        trade = db.get(PaperTrade, booked["id"])
                        trade_created = True
                        gate_result = {
                            "passed": True,
                            "checks": sell_gate["checks"],
                            "reason": "Sell executed" if sell_qty >= quantity_dec else sell_gate["reason"],
                            "executed_quantity": str(sell_qty),
                        }

    elif action == "hold":
        mandate_config = json.loads(portfolio.mandate_config_json or "{}")
        try:
            deployed = _deploy_cash(db, user_id, portfolio, mandate, mandate_config)
        except Exception as exc:  # noqa: BLE001 - never fail the review on the fallback
            logger.warning("Cash deployment failed for mandate %s: %s", mandate, exc)
            deployed = None
        if deployed is not None:
            gate_result = {**deployed["gate_result"], "deploy_cash": {
                "ticker": deployed["ticker"], "quantity": deployed["quantity"],
            }}
            if deployed["trade_id"]:
                trade = db.get(PaperTrade, deployed["trade_id"])
                trade_created = True

    # Overwrite whatever the LLM echoed for `assessment` with the authoritative
    # Python-computed facts, so stored facts can never be model-fabricated.
    if isinstance(final_decision, dict) and assessment_facts is not None:
        final_decision["assessment"] = assessment_facts

    # Horizon for outcome scoring comes from the structured expectation. Only
    # genuine (non-fallback) decisions carry one; fallbacks stay unscored.
    horizon_weeks: int | None = None
    expectation = final_decision.get("expectation") if isinstance(final_decision, dict) else None
    if isinstance(expectation, dict) and expectation.get("horizon_weeks") is not None:
        try:
            horizon_weeks = int(expectation["horizon_weeks"])
        except (TypeError, ValueError):
            horizon_weeks = None

    # Persist LlmPortfolioDecision
    decision_row = LlmPortfolioDecision(
        portfolio_id=portfolio_id,
        review_date=datetime.now(UTC),
        mandate=mandate,
        decision_json=json.dumps(final_decision),
        reflection_json=json.dumps(
            {
                "tool_results": tool_results,
                "gate_result": gate_result,
                "trade_created": trade_created,
                "council": council_result,
            },
            default=str,
        ),
        context_token_estimate=token_estimate,
        status=decision_status,
        horizon_weeks=horizon_weeks,
        error=llm_error,
    )
    db.add(decision_row)
    db.flush()

    # Link trade to decision if created
    if trade_created and trade is not None:
        db.refresh(decision_row)
        trade.ai_decision_id = decision_row.id

    db.commit()

    # Divergence + advice cards
    try:
        divergence = compute_divergence(db, user_id, portfolio_id)
        perf_delta = float(divergence.get("perf_delta", 0.0))
        if abs(perf_delta) > 0.05:
            advice_text = (
                f"Paper portfolio divergence detected (delta {perf_delta:.2%}). "
                "Review recommended. Any trades are never automated — confirm at DKB yourself."
            )
            card = LlmAdviceCard(
                user_id=user_id,
                portfolio_id=portfolio_id,
                divergence_json=json.dumps(divergence),
                advice_text=advice_text,
                performance_delta=Decimal(str(perf_delta)),
                status="new",
            )
            db.add(card)
            db.commit()
    except Exception as exc:
        logger.warning("Divergence check failed: %s", exc)

    # Telegram digest — best-effort notification, never fails the review.
    try:
        from app.foundation.telegram_bot import get_linked_account, send_telegram_message
        from app.foundation.telegram_replies import format_mandate_review_digest, review_digest_wanted

        account = get_linked_account(db, user_id)
        # A HOLD is the usual outcome of every review: only a proposed trade (placed or blocked) is news.
        if account is not None and isinstance(final_decision, dict) and review_digest_wanted(final_decision, decision_status):
            digest = format_mandate_review_digest(
                mandate,
                final_decision,
                gate_result,
                trade_created,
                decision_status,
            )
            if send_telegram_message(db, account.chat_id, digest):
                from app.foundation import alert_budget

                alert_budget.record(db, "mandate")
    except Exception as exc:
        logger.warning("Telegram digest failed for mandate %s: %s", mandate, exc)

    return {
        "portfolio_id": portfolio_id,
        "mandate": mandate,
        "decision": final_decision,
        "gate_result": gate_result,
        "trade_created": trade_created,
        "tool_calls": tool_calls,
        "token_estimate": token_estimate,
        "status": decision_status,
    }
