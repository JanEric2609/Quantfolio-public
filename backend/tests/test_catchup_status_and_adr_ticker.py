"""bar_catch_up status noise and ADR ticker mapping (live-prod check, 2026-12-04)."""
from __future__ import annotations

from conftest import _memory_db

from app import worker


def _capture_inner(monkeypatch, report, hour):
    import app.foundation.bar_catch_up as bc

    seen = {}
    monkeypatch.setattr(worker, "register_cron_job", lambda name, fn, **kw: seen.setdefault("fn", fn) and name)
    monkeypatch.setattr(bc, "catch_up_lagging_bars", lambda db: dict(report))
    monkeypatch.setattr(bc, "retry_split_quarantines", lambda db: {})
    monkeypatch.setattr(worker, "SessionLocal", lambda: _memory_db())
    monkeypatch.setattr(worker, "_utc_hour", lambda: hour)
    if not hasattr(worker.refresh_yesterdays_paper_snapshots, "calls"):  # not already stubbed by the test
        monkeypatch.setattr(worker, "refresh_yesterdays_paper_snapshots", lambda: {"refreshed": 0, "failed": 0})
    worker.register_bar_catch_up_job(None)
    return seen["fn"]


def test_a_provider_that_has_not_published_yet_is_not_degraded_before_the_last_run(monkeypatch):
    slow = {"tried": 100, "caught_up": 0, "still_lagging": 100, "provider_slow": True, "stopped_early": True}
    assert _capture_inner(monkeypatch, slow, 7)()["status"] == "ok"  # 2026-12-04 07:40 and 08:40
    assert _capture_inner(monkeypatch, slow, 12)()["status"] == "degraded"  # still behind at the day's last run


def test_sessions_the_provider_has_no_row_for_are_not_a_stall_but_count_if_unpatched_at_the_last_run(monkeypatch):
    # 2026-12-22: Yahoo had no row for ~700 funds; answering cleanly with nothing is its gap, not a slow provider.
    gap = {"tried": 100, "caught_up": 0, "still_lagging": 0, "no_row": 100}
    assert _capture_inner(monkeypatch, gap, 8)()["status"] == "ok"  # moved nothing, but nothing is stalled
    assert _capture_inner(monkeypatch, gap, 12)()["status"] == "degraded"  # still unpatched when the day is over
    patched = {"tried": 100, "caught_up": 0, "still_lagging": 0, "no_row": 0, "filled_last_print": 100}
    assert _capture_inner(monkeypatch, patched, 12)()["status"] == "ok"  # the fill step closed them


def test_a_run_that_moved_nothing_while_the_provider_answered_is_degraded(monkeypatch):
    stalled = {"tried": 30, "caught_up": 0, "still_lagging": 30}
    assert _capture_inner(monkeypatch, stalled, 8)()["status"] == "degraded"


def test_an_adr_maps_to_its_trading_212_us_symbol(monkeypatch):
    from datetime import UTC, datetime

    from app.foundation.models.entities import BrokerInstrument
    from app.foundation.portfolio import isin_resolver

    db = _memory_db()
    now = datetime.now(UTC)
    for tk, ccy in (("TSFAd_EQ", "EUR"), ("TSM_US_EQ", "USD")):
        db.add(BrokerInstrument(source="trading212", ticker=tk, isin="US8740391003", currency=ccy, synced_at=now))
    db.commit()
    import yfinance

    monkeypatch.setattr(yfinance, "Ticker", lambda isin: type("T", (), {"info": {}})())
    assert isin_resolver._try_resolve_isin("US8740391003", db) == "TSM"


def test_the_last_catch_up_of_the_day_takes_yesterdays_paper_snapshots_again(monkeypatch):
    calls: list[int] = []
    def stub():
        calls.append(1)
        return {"refreshed": 6, "failed": 0}

    stub.calls = calls  # type: ignore[attr-defined]
    monkeypatch.setattr(worker, "refresh_yesterdays_paper_snapshots", stub)
    ok = {"tried": 100, "caught_up": 80, "still_lagging": 20}
    assert _capture_inner(monkeypatch, ok, 8)()["status"] == "ok" and calls == []   # an early run does not
    result = _capture_inner(monkeypatch, ok, 12)()
    assert calls == [1] and result["snapshot_refresh"] == {"refreshed": 6, "failed": 0}
