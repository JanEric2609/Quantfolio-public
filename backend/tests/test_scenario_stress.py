"""Scenario stress on the real book (B7): the table maths and the gathering around it."""
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.foundation import scenario_stress as ss
from app.foundation.core.db import Base


def _memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


def test_losses_scale_with_the_shock():
    out = ss.stress_from(10_000.0, 0.5, 8_000.0)
    by = {s["id"]: s for s in out["scenarios"]}
    assert by["gfc_2008"]["loss_eur"] == 5000.0 and by["gfc_2008"]["value_after_eur"] == 5000.0
    assert by["rates_2022"]["loss_eur"] == 2500.0


def test_dollar_move_only_touches_the_dollar_share():
    out = ss.stress_from(10_000.0, 0.5, None)
    fx = {f["id"]: f["change_eur"] for f in out["fx"]}
    assert fx["eur_up"] == pytest.approx(10_000 * 0.5 * (1 / 1.1 - 1), abs=0.01)
    assert fx["eur_down"] > 0 > fx["eur_up"]
    assert ss.stress_from(10_000.0, 0.0, None)["fx"][0]["change_eur"] == 0.0


def test_reverse_stress_is_the_fall_back_to_the_money_put_in():
    out = ss.stress_from(10_000.0, 0.0, 8_000.0)
    assert out["reverse"]["fall_to_money_in"] == pytest.approx(0.2)
    assert out["reverse"]["already_below"] is False
    below = ss.stress_from(10_000.0, 0.0, 12_000.0)["reverse"]
    assert below["fall_to_money_in"] == 0.0 and below["already_below"] is True
    assert ss.stress_from(10_000.0, 0.0, None)["reverse"] is None
    assert ss.stress_from(10_000.0, 0.0, 0.0)["reverse"] is None


def test_usd_share_reads_the_xray_currency_view():
    assert ss._usd_share({"currency_view": {"rows": [{"name": "EUR", "weight": 0.4}, {"name": "USD", "weight": 0.6}]}}) == 0.6
    assert ss._usd_share({"currency_view": None}) == 0.0
    assert ss._usd_share({}) == 0.0


def test_book_stress_without_positions_says_so():
    db = _memory_db()
    with patch("app.foundation.xray.book_xray", return_value={"available": False}):
        out = ss.book_stress(db, "u1")
    assert out["available"] is False and out["estimate"] is True and out["not_tax_advice"] is True


def test_book_stress_gathers_value_dollar_share_and_contributions():
    db = _memory_db()
    xray = {"available": True, "securities_value": 10_000.0,
            "currency_view": {"rows": [{"name": "USD", "weight": 0.5}], "covered": 1.0}}
    with patch("app.foundation.xray.book_xray", return_value=xray), \
         patch("app.foundation.book_performance.compute_book_performance",
               return_value={"available": True, "value_start_eur": 5000.0, "net_contributions_eur": 3000.0}):
        out = ss.book_stress(db, "u1")
    assert out["available"] and out["usd_share"] == 0.5
    # 5 000 already held at the first snapshot plus 3 000 deposited later: 8 000 in, so a 20 % fall
    assert out["reverse"]["contributions_eur"] == 8000.0
    assert out["reverse"]["fall_to_money_in"] == pytest.approx(0.2)
    with patch("app.foundation.xray.book_xray", return_value=xray), \
         patch("app.foundation.book_performance.compute_book_performance",
               return_value={"available": True, "value_start_eur": 10000.0, "net_contributions_eur": 0.0}):
        # an unchanged book: all of it was already there, so nothing to fall back to
        assert ss.book_stress(db, "u1")["reverse"]["fall_to_money_in"] == 0.0
    assert out["estimate"] is True and out["not_tax_advice"] is True and out["note"]
    with patch("app.foundation.xray.book_xray", return_value=xray), \
         patch("app.foundation.book_performance.compute_book_performance", return_value={"available": False}):
        assert ss.book_stress(db, "u1")["reverse"] is None


def test_stress_endpoint_needs_a_session_and_returns_the_table(monkeypatch):
    from fastapi.testclient import TestClient

    from app.foundation.auth import current_user
    from app.foundation.core.db import get_db
    from app.main import app

    assert TestClient(app).get("/api/portfolio/stress").status_code in (401, 403)

    class _U:
        id = "u1"

    monkeypatch.setattr(ss, "book_stress", lambda _db, uid: {"available": False, "user": uid})
    app.dependency_overrides[current_user] = lambda: _U()
    app.dependency_overrides[get_db] = lambda: object()
    try:
        body = TestClient(app).get("/api/portfolio/stress").json()
    finally:
        app.dependency_overrides.clear()
    assert body == {"available": False, "user": "u1"}
