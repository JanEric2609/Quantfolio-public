"""Check-in 2026-11-19: buy clipped to cash, blank tickers, bar catch-up, quarantine retry, Discover refresh."""
from __future__ import annotations

from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.foundation.core.db import Base
from app.foundation.models.entities import BarSeriesMeta, DiscoverRun, PaperHolding, PaperPortfolio
from conftest import _create_ormless_tables


def _memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    _create_ormless_tables(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


def _bar(db, symbol: str, day: date, close: float = 10.0) -> None:
    db.execute(
        text(
            "INSERT INTO bar_prices (symbol, ts, open, high, low, close, volume, currency, provider) "
            "VALUES (:s, :ts, :c, :c, :c, :c, 1, 'EUR', 'yfinance')"
        ),
        {"s": symbol, "ts": datetime(day.year, day.month, day.day), "c": close},
    )
    db.commit()


# --- Mandate buys are clipped to the cash, not rejected -----------------------------------------


@pytest.fixture
def cash(monkeypatch):
    box = {"cash": Decimal("13290.44")}
    import app.foundation.paper_cash as paper_cash

    monkeypatch.setattr(paper_cash, "paper_cash_balance", lambda portfolio, db: box["cash"])
    return box


def test_an_oversized_whole_unit_buy_is_clipped_to_what_the_cash_pays(cash):
    from app.decision.llm_portfolio.review import _clip_buy_to_cash

    # Mandate A, 2026-11-17: 176 EUNL.DE at ~127.08 against 13,290.44 EUR.
    clipped = _clip_buy_to_cash(None, None, Decimal("176"), Decimal("127.08"))
    assert clipped == Decimal("104")
    assert clipped * Decimal("127.08") + Decimal("0.99") <= cash["cash"]


def test_a_fractional_buy_is_clipped_to_six_decimals(cash):
    from app.decision.llm_portfolio.review import _clip_buy_to_cash

    clipped = _clip_buy_to_cash(None, None, Decimal("200.5"), Decimal("127.08"))
    assert clipped < Decimal("200.5")
    assert clipped == clipped.quantize(Decimal("0.000001"))
    assert clipped * Decimal("127.08") <= cash["cash"] - 1


def test_a_buy_that_fits_or_cannot_fit_at_all_is_left_alone(cash):
    from app.decision.llm_portfolio.review import _clip_buy_to_cash

    assert _clip_buy_to_cash(None, None, Decimal("10"), Decimal("127.08")) == Decimal("10")
    cash["cash"] = Decimal("50")
    # Not one unit fits: unchanged, so CASH_SUFFICIENCY explains the rejection.
    assert _clip_buy_to_cash(None, None, Decimal("3"), Decimal("127.08")) == Decimal("3")


# --- A blank ticker never reaches the provider chain ------------------------------------------


def test_a_review_tool_called_without_a_ticker_answers_without_fetching(monkeypatch):
    import app.foundation.market as market
    from app.decision.llm_portfolio.review import _run_review_tool

    def boom(*args, **kwargs):
        raise AssertionError("provider chain asked for a blank symbol")

    monkeypatch.setattr(market, "history", boom)
    monkeypatch.setattr(market, "quote", boom)
    monkeypatch.setattr(market, "fundamentals", boom)
    for tool in ("get_history_stats", "get_quote", "get_etf_profile"):
        for args in ({}, {"ticker": ""}, {"ticker": "  "}, {"ticker": None}):
            assert "error" in _run_review_tool(None, tool, args)  # type: ignore[arg-type]


def test_history_of_a_blank_symbol_is_empty(monkeypatch):
    import app.foundation.market as market

    monkeypatch.setattr(market, "_history_rows", lambda *a, **k: pytest.fail("fetched a blank symbol"))
    assert market.history(None, "") == []  # type: ignore[arg-type]
    assert market.history(None, "   ") == []  # type: ignore[arg-type]


# --- The last closed session, by exchange calendar --------------------------------------------


def test_last_closed_session_follows_each_exchange():
    from app.foundation.bar_catch_up import last_closed_session

    thursday_morning = datetime(2026, 11, 19, 10, 0, tzinfo=UTC)
    assert last_closed_session("SAP.DE", thursday_morning) == date(2026, 11, 18)
    assert last_closed_session("MSFT", thursday_morning) == date(2026, 11, 18)
    # Tokyo closed at 06:30 UTC; three hours later its bar is due.
    assert last_closed_session("6861.T", thursday_morning) == date(2026, 11, 19)
    # Monday morning: Friday for Europe.
    assert last_closed_session("SAP.DE", datetime(2026, 11, 23, 8, 0, tzinfo=UTC)) == date(2026, 11, 20)
    # No calendar (an index): the last weekday.
    assert last_closed_session("^GSPC", datetime(2026, 11, 23, 8, 0, tzinfo=UTC)) == date(2026, 11, 20)


def test_a_us_holiday_is_not_a_missing_bar():
    from app.foundation.bar_catch_up import last_closed_session

    # Thanksgiving 2026-11-26: on Friday morning Wednesday is the newest US session.
    assert last_closed_session("MSFT", datetime(2026, 11, 27, 10, 0, tzinfo=UTC)) == date(2026, 11, 25)
    assert last_closed_session("SAP.DE", datetime(2026, 11, 27, 10, 0, tzinfo=UTC)) == date(2026, 11, 26)


# --- Catch-up of lagging series ---------------------------------------------------------------

NOW = datetime(2026, 11, 19, 10, 0, tzinfo=UTC)


def _paper_holding(db, ticker: str) -> None:
    portfolio = PaperPortfolio(user_id="u1", name="Mandate A")
    db.add(portfolio)
    db.flush()
    db.add(PaperHolding(portfolio_id=portfolio.id, ticker=ticker, name=ticker, quantity=Decimal("1"),
                        avg_buy_price=Decimal("10")))
    db.commit()


def test_lagging_series_are_the_ones_behind_their_exchange():
    from app.foundation.bar_catch_up import lagging_series

    db = _memory_db()
    _bar(db, "SAP.DE", date(2026, 11, 17))  # missed 11-18: lagging
    _bar(db, "EUNL.DE", date(2026, 11, 18))  # current
    _bar(db, "OLD.DE", date(2026, 10, 1))  # not maintained: ignored
    _bar(db, "EIMI.L", date(2026, 10, 1))  # old, but a paper sleeve holds it
    _paper_holding(db, "EIMI.L")
    _bar(db, "SN", date(2026, 11, 17))
    db.add(BarSeriesMeta(symbol="SN", provider="alpaca", quarantine_reason="split_unadjusted", updated_at=NOW))
    db.commit()

    lagging = lagging_series(db, NOW)
    assert set(lagging) == {"SAP.DE", "EIMI.L"}
    assert lagging["SAP.DE"] == (date(2026, 11, 17), date(2026, 11, 18))


def test_catch_up_fetches_from_the_day_before_the_newest_bar_and_counts():
    from app.foundation.bar_catch_up import catch_up_lagging_bars

    db = _memory_db()
    _bar(db, "SAP.DE", date(2026, 11, 17))
    _bar(db, "ENI.MI", date(2026, 11, 17))
    asked: list[tuple[str, str]] = []

    def ingest(symbol: str, start: str) -> dict:
        asked.append((symbol, start))
        if symbol == "SAP.DE":  # the provider has the day now
            _bar(db, symbol, date(2026, 11, 18))
            return {"success": True}
        return {"success": True}  # ENI.MI: the provider still leaves it out

    report = catch_up_lagging_bars(db, now=NOW, ingest=ingest)
    assert sorted(asked) == [("ENI.MI", "2026-11-16"), ("SAP.DE", "2026-11-16")]
    assert (report["lagging"], report["tried"], report["caught_up"], report["still_lagging"]) == (2, 2, 1, 1)
    assert report["examples"] == ["ENI.MI 2026-11-17 < 2026-11-18"]


def test_one_failing_series_does_not_stop_the_rest():
    from app.foundation.bar_catch_up import catch_up_lagging_bars

    db = _memory_db()
    _bar(db, "AAA.DE", date(2026, 11, 17))
    _bar(db, "BBB.DE", date(2026, 11, 17))

    def ingest(symbol: str, start: str) -> dict:
        if symbol == "AAA.DE":
            raise RuntimeError("provider down")
        _bar(db, symbol, date(2026, 11, 18))
        return {"success": True}

    report = catch_up_lagging_bars(db, now=NOW, ingest=ingest)
    assert report["caught_up"] == 1 and report["still_lagging"] == 1


def test_a_long_run_of_misses_stops_the_run_and_flags_a_slow_provider():
    import app.foundation.bar_catch_up as bcu

    db = _memory_db()
    for i in range(bcu.MAX_MISS_STREAK + 30):
        _bar(db, f"S{i:03d}.DE", date(2026, 11, 17))
    asked: list[str] = []

    def ingest(symbol: str, start: str) -> dict:
        asked.append(symbol)
        return {"success": True}  # the provider leaves every one out

    report = bcu.catch_up_lagging_bars(db, now=NOW, ingest=ingest)
    assert len(asked) == bcu.MAX_MISS_STREAK
    assert report["stopped_early"] is True and report["provider_slow"] is True


def test_nothing_lagging_asks_nothing():
    from app.foundation.bar_catch_up import catch_up_lagging_bars

    db = _memory_db()
    _bar(db, "SAP.DE", date(2026, 11, 18))
    report = catch_up_lagging_bars(db, now=NOW, ingest=lambda s, d: pytest.fail("fetched a current series"))
    assert report["lagging"] == 0 and report["tried"] == 0


# --- Split quarantines are retried daily ------------------------------------------------------


def test_split_quarantines_are_retried_once_a_day_and_a_clean_repull_clears_them():
    from app.foundation.bar_catch_up import retry_split_quarantines

    db = _memory_db()
    db.add_all([
        BarSeriesMeta(symbol="SN", provider="alpaca", quarantine_reason="split_unadjusted",
                      updated_at=NOW - timedelta(hours=26)),
        BarSeriesMeta(symbol="6861.T", provider="yfinance", quarantine_reason="split_unadjusted",
                      updated_at=NOW - timedelta(hours=26)),
        BarSeriesMeta(symbol="ABVX.PA", provider="yfinance", quarantine_reason="split_unadjusted",
                      updated_at=NOW - timedelta(hours=2)),  # re-pulled this morning
        BarSeriesMeta(symbol="SAP.DE", provider="yfinance", updated_at=NOW - timedelta(days=3)),
    ])
    db.commit()
    asked: list[tuple[str, str | None]] = []

    def repull(symbol: str, provider: str | None) -> dict:
        asked.append((symbol, provider))
        if symbol == "SN":
            pin = db.get(BarSeriesMeta, symbol)
            pin.quarantine_reason = None
            db.commit()
        return {"success": True}

    report = retry_split_quarantines(db, now=NOW, repull=repull)
    assert sorted(asked) == [("6861.T", "yfinance"), ("SN", "alpaca")]
    assert report == {"retried": 2, "cleared": ["SN"], "still": ["6861.T"]}


# --- Discover refresh keeps the shortlist under the advisor's 7 days ---------------------------


def _run(db, status: str, age_days: float) -> None:
    db.add(DiscoverRun(user_id="u1", status=status, created_at=NOW - timedelta(days=age_days)))
    db.commit()


def test_discover_refresh_is_due_at_six_days():
    from app.decision.discover.jobs import discover_refresh_due

    db = _memory_db()
    assert discover_refresh_due(db, "u1", now=NOW)  # never ran
    _run(db, "completed", 5.9)
    assert not discover_refresh_due(db, "u1", now=NOW)
    db2 = _memory_db()
    _run(db2, "completed", 6.1)
    assert discover_refresh_due(db2, "u1", now=NOW)


def test_a_failed_run_since_does_not_make_the_shortlist_fresh():
    from app.decision.discover.jobs import discover_refresh_due

    db = _memory_db()
    _run(db, "completed", 7.0)
    _run(db, "failed", 1.0)
    assert discover_refresh_due(db, "u1", now=NOW)


def test_a_run_in_flight_is_not_doubled():
    from app.decision.discover.jobs import discover_refresh_due

    db = _memory_db()
    _run(db, "completed", 9.0)
    _run(db, "running", 0.1)
    assert not discover_refresh_due(db, "u1", now=NOW)


# --- Edges: date parsing, time budget, zero price, the worker job's verdict ---------------------


def test_as_date_reads_strings_aware_datetimes_and_dates():
    from app.foundation.bar_catch_up import _as_date

    assert _as_date(None) is None
    assert _as_date("2026-11-18 23:30:00") == date(2026, 11, 18)
    assert _as_date(datetime(2026, 11, 19, 0, 30, tzinfo=timezone(timedelta(hours=2)))) == date(2026, 11, 18)
    assert _as_date(date(2026, 11, 18)) == date(2026, 11, 18)
    assert _as_date(12345) is None


def test_catch_up_stops_at_its_time_budget():
    from app.foundation.bar_catch_up import catch_up_lagging_bars

    db = _memory_db()
    _bar(db, "SAP.DE", date(2026, 11, 17))
    report = catch_up_lagging_bars(db, now=NOW, max_seconds=-1, ingest=lambda s, d: pytest.fail("past budget"))
    assert report["stopped_early"] and report["tried"] == 0 and report["lagging"] == 1


def test_a_buy_without_a_price_is_left_alone(cash):
    from app.decision.llm_portfolio.review import _clip_buy_to_cash

    assert _clip_buy_to_cash(None, None, Decimal("176"), Decimal("0")) == Decimal("176")
    assert _clip_buy_to_cash(None, None, Decimal("0"), Decimal("127.08")) == Decimal("0")


@pytest.mark.parametrize(
    ("hour", "tried", "still", "status"),
    [
        (12, 40, 20, "degraded"),  # the day's last run leaves half behind
        (12, 40, 5, "ok"),
        (12, 8, 8, "ok"),  # too small a batch to judge
        (7, 40, 20, "ok"),  # an early run that caught some up: the provider is publishing late
        (7, 40, 40, "degraded"),  # a run that moved nothing
    ],
)
def test_bar_catch_up_job_is_degraded_only_when_stuck_or_late_in_the_day(monkeypatch, hour, tried, still, status):
    import app.foundation.bar_catch_up as bcu
    import app.worker as worker

    captured: dict = {}

    def fake_register(name, fn, **kwargs):
        captured["fn"] = fn
        return name

    class _Db:
        closed = False

        def close(self):
            _Db.closed = True

    monkeypatch.setattr(worker, "register_cron_job", fake_register)
    monkeypatch.setattr(worker, "SessionLocal", _Db)
    monkeypatch.setattr(worker, "_utc_hour", lambda: hour)
    monkeypatch.setattr(bcu, "catch_up_lagging_bars",
                        lambda db: {"tried": tried, "still_lagging": still, "caught_up": tried - still})
    monkeypatch.setattr(bcu, "retry_split_quarantines", lambda db: {"retried": 0, "cleared": [], "still": []})

    assert worker.register_bar_catch_up_job(None) == "bar_catch_up"
    result = captured["fn"]()
    assert result["status"] == status and _Db.closed
    assert result["quarantine"] == {"retried": 0, "cleared": [], "still": []}


def test_a_session_sent_without_a_close_is_the_providers_gap_not_a_miss():
    import app.foundation.bar_catch_up as bcu

    db = _memory_db()
    for i in range(bcu.MAX_MISS_STREAK + 30):
        _bar(db, f"S{i:03d}.DE", date(2026, 11, 17))
    asked: list[str] = []

    def ingest(symbol: str, start: str) -> dict:
        asked.append(symbol)
        return {"success": True, "nan_close": ["2026-11-18"]}

    report = bcu.catch_up_lagging_bars(db, now=NOW, ingest=ingest)
    n = bcu.MAX_MISS_STREAK + 30
    assert len(asked) == n  # no miss streak: the provider answered every time
    assert report["no_close"] == n and report["still_lagging"] == 0
    assert report["stopped_early"] is False and "provider_slow" not in report
    assert report["reasons"] == {"session sent without a close": n}

    again = bcu.catch_up_lagging_bars(db, now=NOW + timedelta(hours=1), ingest=ingest)
    assert again["tried"] == n  # asked again every run: the close may arrive any hour


def test_a_backup_close_is_believed_only_inside_the_sessions_own_range():
    from app.foundation.bar_catch_up import close_within_session

    row = {"low": 127.65, "high": 130.155}
    assert close_within_session(130.155, row, 127.705)
    assert close_within_session(127.65, row, 127.705)
    assert not close_within_session(131.0, row, 127.705)  # above the day's high
    assert not close_within_session(100.0, row, 127.705)
    assert not close_within_session(None, row, 127.705)
    assert not close_within_session(float("nan"), row, 127.705)
    assert not close_within_session(130.0, {}, 127.705)  # no range from the primary provider: nothing to check against
    assert not close_within_session(130.0, row, 90.0)  # a 44 % jump from the last stored close


def test_old_gaps_get_a_true_close_while_the_backup_quota_lasts_then_the_last_print(monkeypatch):
    import app.foundation.bar_catch_up as bcu

    monkeypatch.setattr(bcu, "holes_in_recent_bars", lambda *a, **k: {})  # this test is about the expected session only

    db = _memory_db()
    n = bcu.MAX_FILLS_PER_RUN + 4
    for i in range(n):
        _bar(db, f"S{i:03d}.DE", date(2026, 11, 16))
    now = datetime(2026, 11, 19, 10, 0, tzinfo=UTC)  # the expected session is 11-18: one day old, below FILL_AFTER_DAYS
    backup_asked: list[str] = []
    printed: list[str] = []

    def ingest(symbol: str, start: str) -> dict:
        return {"success": True}  # Yahoo leaves the day out altogether

    def fill(symbol: str, day: date, row: dict) -> bool:
        backup_asked.append(symbol)
        return symbol == "S000.DE"

    def last_print(symbol: str, day: date, row: dict) -> bool:
        printed.append(symbol)
        return True

    def bars(symbol: str, day: date) -> dict:
        return {"open": 10.0, "high": 11.0, "low": 9.0, "volume": 5, "close": 10.5}

    report = bcu.catch_up_lagging_bars(db, now=now, ingest=ingest, fill=fill, last_print=last_print, session_bars=bars)
    assert backup_asked == [] and printed == []  # too recent: Yahoo may simply be late

    later = datetime(2026, 11, 20, 10, 0, tzinfo=UTC)  # 11-19 expected now; 11-18 would be two days old
    report = bcu.catch_up_lagging_bars(db, now=later, ingest=ingest, fill=fill, last_print=last_print, session_bars=bars)
    assert backup_asked == [] and printed == []  # the expected session is yesterday's: still recent

    much_later = datetime(2026, 11, 23, 10, 0, tzinfo=UTC)  # Monday; expected Friday 11-20, three days old
    report = bcu.catch_up_lagging_bars(db, now=much_later, ingest=ingest, fill=fill, last_print=last_print, session_bars=bars)
    assert len(backup_asked) == bcu.MAX_FILLS_PER_RUN  # the backup quota is respected
    assert "S000.DE" not in printed  # a true close is not overwritten by a last print
    assert report["filled"] == 1 and report["filled_last_print"] == n - 1
    assert report["still_lagging"] == 0  # filled series are no longer behind


def test_a_session_without_any_trading_data_is_left_alone():
    import app.foundation.bar_catch_up as bcu

    db = _memory_db()
    _bar(db, "AAA.DE", date(2026, 11, 20))
    report = bcu.catch_up_lagging_bars(
        db, now=datetime(2026, 11, 25, 10, 0, tzinfo=UTC), ingest=lambda s, d: {"success": True},
        fill=lambda *a: pytest.fail("filled a day with no data"), last_print=lambda *a: pytest.fail("filled a day with no data"),
        session_bars=lambda s, d: None,
    )
    assert report["filled"] == 0 and report["filled_last_print"] == 0


# --- The fill helpers on their own ---------------------------------------------------------------


class _FakeRegistry:
    def __init__(self, close, ok=True):
        self.close, self.ok, self.asked = close, ok, []

    def get_price_history(self, symbol, start, end, provider):
        self.asked.append((symbol, provider))
        return {"ok": self.ok, "data": [{"date": start, "close": self.close}, {"date": "2020-01-01", "close": 1.0}]}


class _FakeIngester:
    def __init__(self, db=None, close=10.4, ok=True):
        self.registry = _FakeRegistry(close, ok)
        self.frames: list = []
        self.last_nan_close: list[str] = []

    def ingest_bar_prices(self, symbol, start_date=None):
        return {"success": True}

    def _upsert_bars(self, frame, provider):
        self.frames.append((frame, provider))


_ROW = {"open": 10.0, "high": 11.0, "low": 9.0, "volume": 5}


def test_a_backup_close_is_stored_with_its_provider_tag():
    import app.foundation.bar_catch_up as bcu

    db = _memory_db()
    _bar(db, "AAA.DE", date(2026, 11, 17), close=10.0)
    ingester = _FakeIngester()
    assert bcu.fill_missing_close(db, ingester, "AAA.DE", date(2026, 11, 18), _ROW) is True
    frame, provider = ingester.frames[0]
    assert provider == "eod" and float(frame["close"].iloc[0]) == 10.4 and frame["currency"].iloc[0] == "EUR"
    assert ingester.registry.asked == [("AAA.DE", "eod")]


def test_a_backup_close_outside_the_range_or_without_data_is_not_stored():
    import app.foundation.bar_catch_up as bcu

    db = _memory_db()
    _bar(db, "AAA.DE", date(2026, 11, 17), close=10.0)
    day = date(2026, 11, 18)
    assert bcu.fill_missing_close(db, _FakeIngester(close=14.0), "AAA.DE", day, _ROW) is False  # above the day's high
    assert bcu.fill_missing_close(db, _FakeIngester(ok=False), "AAA.DE", day, _ROW) is False  # backup has no answer
    assert bcu.fill_missing_close(db, _FakeIngester(), "AAA.DE", day, {}) is False  # nothing to check it against
    assert bcu.fill_missing_close(db, _FakeIngester(), "NEW.DE", day, _ROW) is False  # no earlier bar to compare with


def test_the_last_print_is_stored_tagged_so_the_real_close_can_replace_it():
    import app.foundation.bar_catch_up as bcu

    db = _memory_db()
    _bar(db, "AAA.DE", date(2026, 11, 17), close=10.0)
    ingester = _FakeIngester()
    assert bcu.fill_from_last_print(db, ingester, "AAA.DE", date(2026, 11, 18), {**_ROW, "close": 10.2}) is True
    frame, provider = ingester.frames[0]
    assert provider == bcu.LAST_PRINT_PROVIDER and float(frame["close"].iloc[0]) == 10.2


def test_yahoo_session_bars_reads_one_day_out_of_the_hourly_bars(monkeypatch):
    import sys
    import types

    import pandas as pd

    import app.foundation.bar_catch_up as bcu

    index = pd.DatetimeIndex(
        ["2026-11-17 09:00", "2026-11-18 09:00", "2026-11-18 10:00", "2026-11-18 11:00"], tz="Europe/Berlin",
    )
    hours = pd.DataFrame(
        {"Open": [1.0, 10.0, 10.5, 10.6], "High": [1.0, 10.8, 11.0, 10.9], "Low": [1.0, 9.9, 10.4, 10.2],
         "Close": [1.0, 10.5, 10.7, float("nan")], "Volume": [1, 2, 3, 0]}, index=index,
    )
    fake = types.SimpleNamespace(Ticker=lambda symbol: types.SimpleNamespace(history=lambda **kw: hours))
    monkeypatch.setitem(sys.modules, "yfinance", fake)
    bcu._hourly_memo.clear()
    assert bcu.yahoo_session_bars("AAA.DE", date(2026, 11, 18)) == {
        "open": 10.0, "high": 11.0, "low": 9.9, "volume": 5.0, "close": 10.7,
    }
    assert bcu.yahoo_session_bars("AAA.DE", date(2026, 11, 19)) is None  # a day Yahoo has no hours for
    empty = types.SimpleNamespace(Ticker=lambda symbol: types.SimpleNamespace(history=lambda **kw: hours.iloc[0:0]))
    monkeypatch.setitem(sys.modules, "yfinance", empty)
    bcu._hourly_memo.clear()
    assert bcu.yahoo_session_bars("AAA.DE", date(2026, 11, 18)) is None


def test_the_default_run_wires_the_real_helpers_and_survives_a_failing_fill(monkeypatch):
    import app.foundation.bar_catch_up as bcu

    monkeypatch.setattr(bcu, "holes_in_recent_bars", lambda *a, **k: {})
    import app.foundation.data_backbone.ingest as ingest_module

    db = _memory_db()
    _bar(db, "HELD.DE", date(2026, 11, 14), close=10.0)
    _bar(db, "OTHER.DE", date(2026, 11, 14), close=10.0)
    _paper_holding(db, "HELD.DE")
    ingester = _FakeIngester()
    monkeypatch.setattr(ingest_module, "DataIngester", lambda session: ingester)

    def bars(symbol, day):
        if symbol == "OTHER.DE":
            raise RuntimeError("yahoo down")  # one failing series never stops the rest
        return {**_ROW, "close": 10.2}

    monkeypatch.setattr(bcu, "yahoo_session_bars", bars)
    report = bcu.catch_up_lagging_bars(db, now=datetime(2026, 11, 23, 10, 0, tzinfo=UTC))
    held_first = [frame["symbol"].iloc[0] for frame, _ in ingester.frames]
    assert held_first == ["HELD.DE"]  # filled; the failing one left for the next run
    assert report["filled"] == 1 and bcu._held_symbols(db) == {"HELD.DE"}


# --- Holes inside a series, and sessions the provider has no row for ------------------------------------------------


def test_holes_are_open_sessions_missing_inside_a_series_that_has_newer_bars():
    import app.foundation.bar_catch_up as bcu

    db = _memory_db()
    now = datetime(2026, 12, 22, 10, 0, tzinfo=UTC)  # Tuesday; Xetra's expected session is Monday the 21st
    for day in (date(2026, 12, 16), date(2026, 12, 17), date(2026, 12, 21)):  # the 18th is missing, the weekend is not a hole
        _bar(db, "HOLE.DE", day)
    for day in (date(2026, 12, 16), date(2026, 12, 17), date(2026, 12, 18), date(2026, 12, 21)):
        _bar(db, "FULL.DE", day)
    _bar(db, "ODD", date(2026, 12, 21))  # a series with a single bar has nothing before the day to compare with
    holes = bcu.holes_in_recent_bars(db, now)
    assert holes == {"HOLE.DE": [date(2026, 12, 18)]}


def test_christmas_is_not_a_hole():
    import app.foundation.bar_catch_up as bcu

    db = _memory_db()
    for day in (date(2026, 12, 23), date(2026, 12, 28)):  # Xetra is shut 24th to 26th
        _bar(db, "XMAS.DE", day)
    _bar(db, "XMAS.DE", date(2026, 12, 22))
    assert bcu.holes_in_recent_bars(db, datetime(2026, 12, 30, 10, 0, tzinfo=UTC)) == {}


def test_holes_get_a_close_and_a_session_with_no_row_is_not_a_miss():
    import app.foundation.bar_catch_up as bcu

    db = _memory_db()
    now = datetime(2026, 12, 22, 10, 0, tzinfo=UTC)
    for i in range(bcu.MAX_MISS_STREAK + 20):
        for day in (date(2026, 12, 16), date(2026, 12, 17)):  # behind: the expected 21st (and the 18th) are missing
            _bar(db, f"S{i:03d}.DE", day)
    _bar(db, "HOLE.DE", date(2026, 12, 16))
    _bar(db, "HOLE.DE", date(2026, 12, 21))
    printed: list[tuple[str, date]] = []

    def last_print(symbol: str, day: date, row: dict) -> bool:
        printed.append((symbol, day))
        return True

    report = bcu.catch_up_lagging_bars(
        db, now=now, ingest=lambda s, d: {"success": True}, fill=lambda *a: False, last_print=last_print,
        session_bars=lambda s, d: {"open": 1.0, "high": 2.0, "low": 0.5, "volume": 1, "close": 1.5},
    )
    n = bcu.MAX_MISS_STREAK + 20
    assert report["tried"] == n and "provider_slow" not in report  # a clean answer with no row never trips the miss streak
    assert report["still_lagging"] == 0 and report["no_row"] == n  # the 21st stays open (one day old), none is a miss
    assert ("HOLE.DE", date(2026, 12, 18)) in printed
    assert report["holes"] >= 1 and report["filled_last_print"] == len(printed)
    assert {s for s, d in printed if d == date(2026, 12, 18)} >= {"HOLE.DE", "S000.DE"}  # the 18th is patched everywhere
