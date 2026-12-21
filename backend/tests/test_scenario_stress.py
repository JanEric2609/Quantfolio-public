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


@pytest.fixture(autouse=True)
def _no_network_history(monkeypatch):
    """The episode gatherer reads price history; in these tests it finds none and falls back to rounded figures."""
    from app.foundation import eur_prices, stress_episodes

    monkeypatch.setattr(eur_prices, "eur_closes", lambda *a, **k: {})
    monkeypatch.setattr(eur_prices, "benchmark_ticker", lambda db: "EUNL.DE")
    stress_episodes.reset_memo()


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


def _series(points):
    return {d: v for d, v in points}


def test_peak_to_trough_measures_the_worst_fall_inside_the_window():
    from app.foundation.stress_episodes import peak_to_trough

    closes = _series([("2022-01-03", 100.0), ("2022-01-10", 110.0), ("2022-03-01", 99.0), ("2022-04-01", 105.0),
                      ("2022-06-01", 88.0), ("2022-06-30", 95.0)])
    hit = peak_to_trough(closes, "2022-01-01", "2022-07-01")
    assert hit == {"shock": -0.2, "peak": "2022-01-10", "trough": "2022-06-01"}


def test_peak_to_trough_refuses_a_series_that_misses_the_window_edges():
    from app.foundation.stress_episodes import peak_to_trough

    late = _series([(f"2009-0{m}-0{d}", 100.0 - m - d) for m in range(3, 8) for d in (1, 2)])
    assert peak_to_trough(late, "2007-10-01", "2009-03-31") is None  # series starts after the window
    short = _series([("2020-02-03", 100.0), ("2020-03-20", 70.0)])
    assert peak_to_trough(short, "2020-02-01", "2020-03-31") is None  # fewer than five bars
    early_end = _series([(f"2020-02-{d:02d}", 100.0 - d) for d in range(3, 12)])
    assert peak_to_trough(early_end, "2020-02-01", "2020-03-31") is None  # ends weeks before the window ends


def test_a_rising_window_is_not_a_measurement():
    from app.foundation import stress_episodes as se

    rising = _series([(f"2022-0{m}-15", 100.0 + m) for m in range(1, 10)] + [("2021-12-02", 99.0), ("2022-10-30", 120.0)])
    assert se.peak_to_trough(rising, "2021-12-01", "2022-10-31")["shock"] == 0.0


def test_measured_episodes_prefer_a_measurement_and_label_the_fallback(monkeypatch):
    from app.foundation import eur_prices, stress_episodes as se

    drop = {f"2022-{m:02d}-15": 100.0 - 17 * (m - 1) / 9 for m in range(1, 11)}
    drop["2021-12-02"] = 100.0
    drop["2022-10-30"] = 83.0

    def fake(db, symbol, days=0, **k):
        return drop if symbol == "EUNL.DE" else {}

    monkeypatch.setattr(eur_prices, "eur_closes", fake)
    se.reset_memo()
    rows = {r["id"]: r for r in se.measured_episodes(_memory_db())}
    r22 = rows["rates_2022"]
    assert r22["source"] == "measured" and r22["shock"] == pytest.approx(-0.17, abs=0.001)
    assert r22["rounded_shock"] == -0.25 and r22["series"].startswith("EUNL.DE")
    assert rows["gfc_2008"]["source"] == "rounded" and rows["gfc_2008"]["shock"] == -0.50
    assert "tariffs_2025" not in rows  # no measurement and never a rounded figure: left out, not invented


def test_stress_from_uses_measured_rows_for_the_loss():
    rows = [{"id": "rates_2022", "label": "x", "shock": -0.17, "rounded_shock": -0.25, "source": "measured",
             "series": "EUNL.DE", "peak": "2022-01-04", "trough": "2022-10-12"}]
    out = ss.stress_from(10_000.0, 0.0, None, rows)
    by = {s["id"]: s for s in out["scenarios"]}
    assert by["rates_2022"]["loss_eur"] == 1700.0 and by["rates_2022"]["rounded_shock"] == -0.25
    assert by["mild"]["source"] == "rounded"


def test_concentration_names_the_biggest_holding_country_and_sector():
    from app.foundation.concentration_stress import concentration_from

    out = concentration_from(
        [("World fund", True, 9000.0), ("Stock A", False, 600.0), ("Stock B", False, 400.0)], 10_000.0,
        {"rows": [{"name": "United States", "weight": 0.6}, {"name": "Other", "weight": 0.3}]},
        {"rows": [{"name": "Unclassified", "weight": 0.9}]})
    assert out["available"] and out["holdings"] == 3 and out["top1_weight"] == 0.9 and out["top3_weight"] == 1.0
    assert out["effective_holdings"] == pytest.approx(1 / (0.81 + 0.0036 + 0.0016), abs=0.01)
    by = {s["id"]: s for s in out["shocks"]}
    assert by["largest_holding"]["loss_eur"] == 4500.0 and by["largest_holding"]["is_fund"] is True
    assert by["largest_country"]["loss_eur"] == pytest.approx(1800.0)  # 30 % of 60 % of 10 000
    assert "largest_sector" not in by  # only unclassified: nothing to name
    assert concentration_from([], 0.0, None, None) == {"available": False}


def test_book_stress_carries_the_concentration_block():
    db = _memory_db()
    xray = {"available": True, "securities_value": 10_000.0, "currency_view": None, "country_view": None, "sector_view": None}
    with patch("app.foundation.xray.book_xray", return_value=xray), \
         patch("app.foundation.book_performance.compute_book_performance", return_value={"available": False}), \
         patch("app.foundation.live_positions.combined_positions", return_value=[]):
        out = ss.book_stress(db, "u1")
    assert out["concentration"] == {"available": False}


def test_loss_ladder_and_the_fall_equal_to_a_year_of_saving():
    out = ss.stress_from(10_000.0, 0.0, 8_000.0, [], saving_per_year=1_200.0)
    assert [r["loss_eur"] for r in out["ladder"]] == [1000.0, 2000.0, 3000.0, 4000.0, 5000.0]
    assert out["fall_equal_to_a_year_of_saving"] == 0.12 and out["saving_per_year_eur"] == 1200.0
    none = ss.stress_from(10_000.0, 0.0, None, [], saving_per_year=None)
    assert none["fall_equal_to_a_year_of_saving"] is None and none["saving_per_year_eur"] is None
    assert ss.stress_from(0.0, 0.0, None, [])["ladder"] == []


def test_the_saving_rate_needs_a_long_enough_record():
    db = _memory_db()
    xray = {"available": True, "securities_value": 10_000.0, "currency_view": None, "country_view": None, "sector_view": None}
    for days, expect in ((30, None), (180, 1000.0 / 180 * 365)):
        perf = {"available": True, "value_start_eur": 5000.0, "net_contributions_eur": 1000.0, "days": days}
        with patch("app.foundation.xray.book_xray", return_value=xray), \
             patch("app.foundation.book_performance.compute_book_performance", return_value=perf), \
             patch("app.foundation.live_positions.combined_positions", return_value=[]):
            got = ss.book_stress(db, "u1")["saving_per_year_eur"]
        assert got == (None if expect is None else round(expect, 2))


def test_rounded_fallback_rows_are_asked_again_after_ten_minutes_not_twelve_hours(monkeypatch):
    import time as _time

    from app.foundation import eur_prices, stress_episodes as se

    monkeypatch.setattr(eur_prices, "eur_closes", lambda db, symbol, days=0, **k: {})
    se.reset_memo()
    db = _memory_db()
    assert any(r["source"] == "rounded" for r in se.measured_episodes(db))
    now = _time.monotonic()
    monkeypatch.setattr(se.time, "monotonic", lambda: now + 601)
    stamp = next(iter(se._memo.values()))[0]
    assert now + 601 - stamp >= se._TTL_SECONDS  # expired: the next call measures again
