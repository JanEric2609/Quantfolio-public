"""R3: today's weights replayed through past crises (pure maths and the gatherer)."""
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.foundation import book_replay as br
from app.foundation.core.db import Base
from app.foundation.stress_episodes import Episode

EP = Episode("t", "Test", "2022-01-01", "2022-03-31", None)


def _memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


def _daily(values: list[float], start: str = "2022-01-03") -> dict[str, float]:
    d0 = date.fromisoformat(start)
    return {(d0 + timedelta(days=i)).isoformat(): v for i, v in enumerate(values)}


def _fall_series() -> dict[str, float]:
    # 100 up to 110 (peak), down to 88 (trough, -20 %), back to 112, over 80+ days so both window edges are covered
    vals = [100.0 + i * 10 / 9 for i in range(10)] + [110.0 - i * 22 / 20 for i in range(1, 21)] + [88.0 + i for i in range(1, 25)]
    vals += [112.0] * (85 - len(vals))
    return _daily(vals, "2022-01-01")


def test_a_single_holding_reproduces_its_own_drawdown_exactly():
    s = _fall_series()
    out = br.replay_window({"A": 1.0}, {"A": s}, None, EP)
    assert out["available"] and out["book_fall"] == pytest.approx(-0.2, abs=0.002)
    assert out["own_history_share"] == 1.0 and out["proxy_share"] == 0.0 and out["uncovered_share"] == 0.0
    assert out["worst_day"] < 0 and out["worst_week"] < out["worst_day"]
    assert out["days_peak_to_recovery"] is not None and out["days_peak_to_recovery"] > 0


def test_a_flat_holding_halves_the_fall_of_a_fifty_fifty_book():
    s = _fall_series()
    flat = _daily([50.0] * 85, "2022-01-01")
    out = br.replay_window({"A": 0.5, "B": 0.5}, {"A": s, "B": flat}, None, EP)
    assert out["book_fall"] == pytest.approx(-0.1, abs=0.01)


def test_missing_history_uses_the_proxy_and_says_so():
    s = _fall_series()
    out = br.replay_window({"A": 0.6, "B": 0.4}, {"A": s}, s, EP)
    assert out["own_history_share"] == 0.6 and out["proxy_share"] == 0.4 and out["uncovered_share"] == 0.0
    assert out["book_fall"] == pytest.approx(-0.2, abs=0.002)


def test_without_own_history_or_proxy_the_share_is_uncovered_or_the_episode_unavailable():
    s = _fall_series()
    out = br.replay_window({"A": 0.7, "B": 0.3}, {"A": s}, None, EP)
    assert out["uncovered_share"] == 0.3 and out["own_history_share"] == 0.7
    assert br.replay_window({"A": 1.0}, {}, None, EP) == {"id": "t", "label": "Test", "available": False}


def test_a_series_starting_after_the_window_is_not_own_history():
    late = _daily([100.0] * 40, "2022-02-20")
    out = br.replay_window({"A": 1.0}, {"A": late}, None, EP)
    assert out["available"] is False


def test_book_replay_gathers_weights_and_skips_derivatives(monkeypatch):
    from app.foundation import eur_prices, live_positions

    pos = [
        SimpleNamespace(isin="I1", ticker="AAA", value=Decimal("800"), security_type="FUND", key="I1"),
        SimpleNamespace(isin="I2", ticker="WAR", value=Decimal("200"), security_type="WARRANT", key="I2"),
    ]
    monkeypatch.setattr(live_positions, "combined_positions", lambda *a, **k: pos)
    monkeypatch.setattr(live_positions, "asset_type_for", lambda t: "derivative" if t == "WARRANT" else "etf")
    monkeypatch.setattr(eur_prices, "benchmark_ticker", lambda db: "EUNL.DE")
    monkeypatch.setattr(eur_prices, "eur_closes", lambda db, sym, days=0, **k: {})
    out = br.book_replay(_memory_db(), "u1")
    assert out["estimate"] is True and out["not_tax_advice"] is True
    assert out["available"] is False and len(out["episodes"]) == 4  # no prices anywhere: honest "unavailable"
    monkeypatch.setattr(live_positions, "combined_positions", lambda *a, **k: [])
    assert br.book_replay(_memory_db(), "u1")["available"] is False


def test_a_holding_whose_first_bar_is_too_late_to_follow_is_not_counted_as_covered():
    early = _fall_series()
    late = {d: v for d, v in _fall_series().items() if d >= "2022-01-20"}
    out = br.replay_window({"A": 0.5, "B": 0.5}, {"A": early, "B": late}, None, EP)
    assert out["available"]
    assert out["own_history_share"] + out["proxy_share"] + out["uncovered_share"] == pytest.approx(1.0, abs=0.001)
    assert out["own_history_share"] == 0.5 and out["uncovered_share"] == 0.5
