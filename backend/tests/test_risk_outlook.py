"""Horizon outlook and plan stresses on the Risk tab."""
from __future__ import annotations

from app.foundation import risk_outlook
from app.foundation.wealth_planner import PlanInputs


def _inputs(**kw) -> PlanInputs:
    base = dict(start_value=10_000.0, monthly_contribution=100.0, years=20, real_return=0.04, volatility=0.15,
                goal=20_000.0, paths=2_000)
    return PlanInputs(**{**base, **kw})


def test_horizons_have_ranges_falls_and_stresses() -> None:
    rows = risk_outlook.outlook(_inputs(), crash=-0.5)
    assert [r["years"] for r in rows] == list(risk_outlook.HORIZONS)
    one, ten = rows[0], rows[3]
    assert [s["id"] for s in one["stresses"]] == ["crash_now", "lower_returns"]
    assert [s["id"] for s in ten["stresses"]] == ["crash_now", "crash_late", "flat_years", "lower_returns"]
    base = ten["base"]
    assert base["p5"] < base["p50"] < base["p95"]
    assert ten["paid_in"] == 22_000.0
    # A deeper fall is never more likely than a shallower one, and a longer horizon only adds chances.
    assert one["falls"][0]["probability"] >= one["falls"][1]["probability"]
    assert ten["falls"][0]["probability"] >= one["falls"][0]["probability"]


def test_every_stress_is_worse_than_the_base_case() -> None:
    ten = risk_outlook.outlook(_inputs(), crash=-0.5)[3]
    for s in ten["stresses"]:
        assert s["p50"] < ten["base"]["p50"], s["id"]
        assert s["goal_probability"] <= ten["base"]["goal_probability"], s["id"]
    by = {s["id"]: s for s in ten["stresses"]}
    # With money still going in, the same fall hurts more at the end than at the start.
    assert by["crash_late"]["p50"] < by["crash_now"]["p50"]


def test_no_goal_means_no_goal_chance() -> None:
    assert risk_outlook.outlook(_inputs(goal=None), crash=-0.5)[0]["base"]["goal_probability"] is None


def test_crash_now_without_contributions_halves_the_outcome() -> None:
    ten = risk_outlook.outlook(_inputs(monthly_contribution=0.0), crash=-0.5)[3]
    crash = next(s for s in ten["stresses"] if s["id"] == "crash_now")
    assert abs(crash["p50"] - ten["base"]["p50"] / 2) < 1.0


def test_book_outlook_empty_book() -> None:
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.foundation.core.db import Base

    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine, autoflush=False, autocommit=False)()
    out = risk_outlook.book_outlook(db, "nobody")
    assert out["available"] is False and out["estimate"] is True and out["not_tax_advice"] is True


def test_book_outlook_uses_the_measured_2008_fall(monkeypatch) -> None:
    from app.foundation import stress_episodes, wealth_planner, xray

    seen: dict = {}
    monkeypatch.setattr(xray, "book_xray", lambda db, u: {"available": True, "securities_value": 10_000})
    monkeypatch.setattr(wealth_planner, "book_plan_inputs", lambda *a, **k: seen.update(k) or (_inputs(), "test"))
    monkeypatch.setattr(stress_episodes, "measured_episodes",
                        lambda db: [{"id": "gfc_2008", "shock": -0.4, "source": "measured"}])
    out = risk_outlook.book_outlook(None, "u")  # type: ignore[arg-type]
    assert out["available"] and out["crash"] == -0.4 and out["crash_measured"] is True
    assert len(out["horizons"]) == 5
    assert seen["start_value"] == 10_000.0


def test_new_risk_endpoints_need_a_session(monkeypatch) -> None:
    from fastapi.testclient import TestClient

    from app.foundation import what_if
    from app.foundation.auth import current_user
    from app.foundation.core.db import get_db
    from app.main import app

    client = TestClient(app)
    for path in ("/api/portfolio/outlook", "/api/portfolio/stress/what-if"):
        assert client.get(path).status_code in (401, 403)

    class _U:
        id = "u1"

    monkeypatch.setattr(risk_outlook, "book_outlook", lambda _db, uid: {"user": uid})
    monkeypatch.setattr(what_if, "book_what_if", lambda _db, uid: {"user": uid})
    app.dependency_overrides[current_user] = lambda: _U()
    app.dependency_overrides[get_db] = lambda: object()
    try:
        assert client.get("/api/portfolio/outlook").json() == {"user": "u1"}
        assert client.get("/api/portfolio/stress/what-if").json() == {"user": "u1"}
    finally:
        app.dependency_overrides.clear()
