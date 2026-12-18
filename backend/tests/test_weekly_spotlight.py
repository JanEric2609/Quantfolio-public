"""The weekly spotlight reads existing functions only; a block that fails is dropped, not guessed."""
from datetime import UTC, datetime, timedelta

import pytest
from desk_helpers import make_user
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.decision import weekly_spotlight
from app.foundation.core.db import Base
from app.foundation.models.entities import DiscoveryPrediction


def _memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


@pytest.fixture(autouse=True)
def _no_context_cache(monkeypatch):
    """No test reaches the network: the calendar and positioning reads are stubbed empty unless a test says otherwise."""
    from app.foundation import cot, seasonality

    monkeypatch.setattr(seasonality, "current_month_lines", lambda db, today=None: [])
    monkeypatch.setattr(cot, "current_readings", lambda today=None: [])
    weekly_spotlight.reset_context_cache()
    yield
    weekly_spotlight.reset_context_cache()


def _stub_market(monkeypatch, *, regime=True, ciss=True):
    from app.foundation import ciss as ciss_mod
    import app.lab.regime as regime_mod

    monkeypatch.setattr(regime_mod, "get_or_refresh_regime", lambda db: (
        {"available": True, "label": "calm", "state_since": "2026-10-01", "vix": 14.2} if regime
        else {"available": False, "label": "unknown"}))
    monkeypatch.setattr(ciss_mod, "current_reading", lambda: (
        {"available": True, "level": "calm", "percentile": 0.31, "as_of": "2026-12-17"} if ciss
        else {"available": False}))


def _stub_xray(monkeypatch, payload):
    import app.foundation.xray as xray

    monkeypatch.setattr(xray, "book_xray", lambda db, uid: payload)


def _prediction(db, user, symbol, conviction, start, status="pending"):
    now = datetime.now(UTC)
    db.add(DiscoveryPrediction(
        user_id=user.id, run_id="r", symbol=symbol, predicted_at=now - timedelta(days=3), resolve_at=now + timedelta(days=26),
        conviction=conviction, price_at_prediction=start, outcome_status=status, horizon_days=29))
    db.flush()


def test_market_block_reads_regime_and_stress(monkeypatch):
    _stub_market(monkeypatch)
    out = weekly_spotlight._market(_memory_db())
    assert out == {"available": True, "regime": "calm", "regime_since": "2026-10-01", "vix": 14.2,
                   "stress_level": "calm", "stress_percentile": 0.31, "stress_as_of": "2026-12-17"}


def test_market_block_with_nothing_readable_is_unavailable(monkeypatch):
    _stub_market(monkeypatch, regime=False, ciss=False)
    out = weekly_spotlight._market(_memory_db())
    assert out["available"] is False and out["regime"] is None and out["stress_level"] is None


def test_book_block_leads_with_the_biggest_known_rows(monkeypatch):
    rows = lambda *r: {"rows": [{"name": n, "weight": w} for n, w in r]}  # noqa: E731
    _stub_xray(monkeypatch, {"available": True, "positions": 5, "currency_view": rows(("USD", 0.6), ("EUR", 0.4)),
                             "country_view": rows(("Not classified", 0.6), ("Other", 0.5), ("United States", 0.3)),
                             "sector_view": None})
    out = weekly_spotlight._book(_memory_db(), "u")
    assert out["top_currency"] == {"name": "USD", "weight": 0.6}
    assert out["top_country"] == {"name": "United States", "weight": 0.3}
    assert out["top_sector"] is None and out["positions"] == 5


def test_book_block_without_a_book_is_unavailable(monkeypatch):
    _stub_xray(monkeypatch, {"available": False})
    assert weekly_spotlight._book(_memory_db(), "u") == {"available": False}


def test_discover_block_counts_and_ranks_open_calls(monkeypatch):
    import app.foundation.market as market

    db = _memory_db()
    user = make_user(db, "admin", "owner")
    prices = {"AAA": 110.0, "BBB": 90.0, "CCC": 100.0, "DDD": 100.0}
    monkeypatch.setattr(market, "latest_cached_close", lambda _db, sym: prices.get(sym))
    for sym, conv in (("AAA", 0.9), ("BBB", 0.7), ("CCC", 0.8), ("DDD", 0.1)):
        _prediction(db, user, sym, conv, 100.0)
    out = weekly_spotlight._discover(db, user.id)
    assert out["open_calls"] == 4
    assert (out["up_since_call"], out["down_since_call"]) == (1, 1)
    assert [c["symbol"] for c in out["top_calls"]] == ["AAA", "CCC", "BBB"]
    tr = out["track_record"]
    assert tr["resolved"] == 0 and tr["enough"] is False


def test_build_drops_a_failing_block_and_keeps_the_rest(monkeypatch):
    _stub_market(monkeypatch)
    _stub_xray(monkeypatch, {"available": False})

    def boom(*_a, **_k):
        raise ValueError("no")

    monkeypatch.setattr(weekly_spotlight, "_discover", boom)
    db = _memory_db()
    out = weekly_spotlight.build(db, make_user(db, "admin", "owner").id)
    assert out["discover"] == {"available": False}
    assert out["market"]["available"] is True
    assert out["context_only"] is True and "information only" in out["footer"]


@pytest.fixture
def api():
    from app.foundation.auth import current_user
    from app.foundation.core.db import get_db
    from app.main import app

    db = _memory_db()
    admin = make_user(db, "admin", "owner")
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[current_user] = lambda: admin
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def test_endpoint_returns_the_spotlight(api, monkeypatch):
    _stub_market(monkeypatch)
    _stub_xray(monkeypatch, {"available": False})
    resp = api.get("/api/spotlight")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert set(body) >= {"generated_at", "context_only", "footer", "market", "discover", "book", "context"}
    assert body["discover"]["open_calls"] == 0


def test_context_block_reads_calendar_and_positioning_and_caches_the_answer(monkeypatch):
    from app.foundation import cot, seasonality

    calls = {"n": 0}

    def lines(db, today=None):
        calls["n"] += 1
        return [{"index": "S&P 500", "ticker": "^GSPC", "month": 12, "years": 30, "up_years": 22,
                 "up_share": 22 / 30, "median": 0.014}]

    monkeypatch.setattr(seasonality, "current_month_lines", lines)
    monkeypatch.setattr(cot, "current_readings", lambda today=None: [
        {"key": "eur", "label": "Euro", "group": "leveraged funds", "side": "net long", "percentile": 0.8,
         "as_of": "2026-12-15", "net_share": 0.1, "weeks": 156}])
    db = _memory_db()
    first = weekly_spotlight._context(db)
    assert first["available"] is True and first["seasonality"][0]["years"] == 30
    assert first["positioning"][0]["key"] == "eur"
    assert weekly_spotlight._context(db) is first and calls["n"] == 1


def test_an_empty_context_read_is_unavailable_and_retried():
    db = _memory_db()
    assert weekly_spotlight._context(db)["available"] is False
    assert weekly_spotlight._context_cache is None
