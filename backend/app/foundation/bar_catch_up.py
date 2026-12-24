"""Catch up daily bar series that miss their exchange's last closed session.

Check-in 2026-11-19: at 01:24 UTC Yahoo answered the nightly prefetch without
the 2026-11-18 bar for nearly every European listing (Xetra 2 of 91, London 4
of 78) and half the US ones. Ingestion rejected the row that came back with
a NaN close, stored nothing new, and still reported success, so nothing
asked again: paper sleeves, Discover's stages and the advisor ran on
2026-11-17 closes. Yahoo had the bars a few hours later.

:func:`catch_up_lagging_bars` asks again for every series that should hold a
newer bar than it does:

* a series is *maintained* when its newest bar is at most
  :data:`MAINTAINED_DAYS` old, and every symbol a paper sleeve holds counts
  whatever its age (EIMI.L sat at 2026-11-13: it is in no universe the
  nightly prefetch walks);
* it *lags* when its exchange has closed a session after its newest bar, at
  least :data:`GRACE` ago. Exchange holidays come from the same calendars
  the bar guard uses (``bar_guard.calendar_code``), so a US holiday does
  not refetch every US series; a symbol without a known calendar expects
  the last weekday.

Quarantined series are left to their own repair path.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pandas as pd
from sqlalchemy import text
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

#: A series whose newest bar is older than this is not maintained daily (a
#: delisted name, a one-off lookup) and is not chased, unless a paper sleeve
#: holds it.
MAINTAINED_DAYS = 10
#: How long after a session's close its bar is expected from the provider.
GRACE = pd.Timedelta(hours=3)
#: Consecutive series with no new bar after which a run stops asking the provider.
MAX_MISS_STREAK = 100
#: How far back to look for the last closed session.
_LOOKBACK_DAYS = 10
#: 2026-12-18: Yahoo sent that Friday for ~680 ETFs with open, high, low and volume but an empty close, and had not
#: filled it two days later. Those series are asked again every run (the close may arrive any hour), but an empty
#: close is the provider's gap, not a slow provider, so it does not feed the miss streak. Meanwhile the backup
#: provider may fill the close, at most this many series a run: EOD's free tier is 20 calls a day, of which the
#: nightly cross-check takes 14 (``cross_check.EODHD_PER_NIGHT``).
MAX_FILLS_PER_RUN = 6
#: The backup provider's close must lie inside the session's own high-low range (Yahoo sent both), within this slack.
FILL_RANGE_SLACK = 0.002
#: ... and within this fraction of the previous stored close.
FILL_MAX_JUMP = 0.25
FILL_PROVIDER = "eod"
#: Provider tag of a bar whose close is the session's last traded price (Yahoo's last hourly print), stored when
#: neither Yahoo's own close nor the backup provider has one yet. The next Yahoo pull overwrites it.
LAST_PRINT_PROVIDER = "yahoo_last_print"
#: Missing sessions of a series that has older bars are patched this many calendar days back (2026-12-18: Yahoo sent
#: no row for ~700 funds, and later bars made the series look current, so only the hole was left).
HOLE_DAYS = 5
#: The fill step has its own time budget: the ingest loop may have used up :func:`catch_up_lagging_bars`' own.
MAX_FILL_SECONDS = 420.0
#: Hourly bars per symbol for the current run (``yahoo_session_bars``): one Yahoo call serves every day of a series.
_hourly_memo: dict[str, Any] = {}


def _as_date(value: Any) -> date | None:
    if value is None:
        return None
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            value = value.astimezone(UTC)
        return value.date()
    if isinstance(value, date):
        return value
    return None


def last_closed_session(symbol: str, now: datetime | None = None) -> date:
    """The newest session of *symbol*'s exchange that closed at least :data:`GRACE` before *now*.

    Without a known calendar (indices, FX, unknown suffixes): the last
    weekday before today (UTC).
    """
    from app.foundation.data_backbone.bar_guard import _calendar, calendar_code

    moment = now or datetime.now(UTC)
    moment = moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)
    now_ts = pd.Timestamp(moment)
    today_date = moment.date()
    code = calendar_code(symbol)
    if code is not None:
        try:
            cal = _calendar(code)
            for back in range(_LOOKBACK_DAYS + 1):
                d = today_date - timedelta(days=back)
                day = pd.Timestamp(d)
                if day < cal.first_session or day > cal.last_session or not cal.is_session(day):
                    continue
                if cal.session_close(day) + GRACE <= now_ts:
                    return d
        except Exception:  # noqa: BLE001 - an unknown calendar falls back to weekdays
            logger.debug("bar_catch_up: calendar %s unusable for %s", code, symbol, exc_info=True)
    day = today_date - timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day


def _newest_bars(db: Session, now: datetime) -> dict[str, date]:
    """Newest bar date of every series maintained in the last :data:`MAINTAINED_DAYS`, plus every paper holding."""
    since = now - timedelta(days=MAINTAINED_DAYS)
    newest: dict[str, date] = {}
    rows = db.execute(
        text("SELECT symbol, MAX(ts) FROM bar_prices WHERE ts >= :since GROUP BY symbol"),
        {"since": since},
    ).all()
    for symbol, ts in rows:
        day = _as_date(ts)
        if symbol and day is not None:
            newest[str(symbol).upper()] = day

    from app.foundation.models.entities import PaperHolding

    held = {
        str(t).upper()
        for (t,) in db.query(PaperHolding.ticker)
        .filter(PaperHolding.ticker.isnot(None), PaperHolding.ticker != "", PaperHolding.quantity > 0)
        .distinct()
        .all()
    }
    for symbol in sorted(held - set(newest)):
        day = _as_date(
            db.execute(text("SELECT MAX(ts) FROM bar_prices WHERE symbol = :s"), {"s": symbol}).scalar()
        )
        if day is not None:  # no bars at all: left to the full backfill paths
            newest[symbol] = day
    return newest


def _quarantined(db: Session) -> set[str]:
    from app.foundation.models.entities import BarSeriesMeta

    return {
        str(s).upper()
        for (s,) in db.query(BarSeriesMeta.symbol).filter(BarSeriesMeta.quarantine_reason.isnot(None)).all()
    }


def lagging_series(db: Session, now: datetime | None = None) -> dict[str, tuple[date, date]]:
    """``{symbol: (newest stored bar, expected session)}`` for every series behind its exchange."""
    now = now or datetime.now(UTC)
    skip = _quarantined(db)
    out: dict[str, tuple[date, date]] = {}
    for symbol, newest in _newest_bars(db, now).items():
        if symbol in skip:
            continue
        expected = last_closed_session(symbol, now)
        if newest < expected:
            out[symbol] = (newest, expected)
    return out


def sessions_behind(symbol: str, newest: date, expected: date) -> int:
    """How many of the exchange's sessions lie after *newest* up to *expected* (weekdays where it has no calendar)."""
    from app.foundation.data_backbone.bar_guard import _calendar, calendar_code

    code = calendar_code(symbol)
    if code is not None:
        try:
            return len(_calendar(code).sessions_in_range(pd.Timestamp(newest + timedelta(days=1)), pd.Timestamp(expected)))
        except Exception:  # noqa: BLE001 - an unusable calendar falls back to weekdays
            logger.debug("bar_catch_up: calendar %s unusable for %s", code, symbol, exc_info=True)
    days = (newest + timedelta(days=k) for k in range(1, (expected - newest).days + 1))
    return sum(1 for d in days if d.weekday() < 5)


def holes_in_recent_bars(db: Session, now: datetime | None = None, days: int = HOLE_DAYS) -> dict[str, list[date]]:
    """``{symbol: [session days]}`` missing from a series that has bars before them, inside the last *days* days.

    Only days the exchange was open count (its calendar; series without one are skipped), only up to the series'
    expected session (the newest one is the lagging path's) and only days at least :data:`FILL_AFTER_DAYS` old.
    """
    from app.foundation.data_backbone.bar_guard import _calendar, calendar_code

    now = now or datetime.now(UTC)
    today = now.astimezone(UTC).date()
    since = now - timedelta(days=days + MAINTAINED_DAYS)
    have: dict[str, set[date]] = {}
    for symbol, ts in db.execute(text("SELECT symbol, ts FROM bar_prices WHERE ts >= :since"), {"since": since}).all():
        day = _as_date(ts)
        if symbol and day is not None:
            have.setdefault(str(symbol).upper(), set()).add(day)
    skip = _quarantined(db)
    sessions: dict[tuple[str, date], bool] = {}

    def is_open(code: str, day: date) -> bool:
        key = (code, day)
        if key not in sessions:
            try:
                sessions[key] = bool(_calendar(code).is_session(pd.Timestamp(day)))
            except Exception:  # noqa: BLE001 - an unusable calendar means no holes for it
                sessions[key] = False
        return sessions[key]

    out: dict[str, list[date]] = {}
    for symbol, dates in have.items():
        code = calendar_code(symbol)
        if code is None or symbol in skip:
            continue
        expected = last_closed_session(symbol, now)
        first = min(dates)
        missing = [
            d for k in range(FILL_AFTER_DAYS, days + 1)
            if (d := today - timedelta(days=k)) < expected and d > first and d not in dates and is_open(code, d)
        ]
        if missing:
            out[symbol] = sorted(missing)
    return out


def catch_up_lagging_bars(
    db: Session,
    *,
    now: datetime | None = None,
    max_seconds: float = 900.0,
    ingest: Callable[[str, str], dict[str, Any]] | None = None,
    fill: Callable[[str, date, dict[str, Any]], bool] | None = None,
    last_print: Callable[[str, date, dict[str, Any]], bool] | None = None,
    session_bars: Callable[[str, date], dict[str, Any] | None] | None = None,
) -> dict[str, Any]:
    """Fetch the missing days of every lagging series, within *max_seconds*.

    Returns ``{lagging, tried, caught_up, still_lagging, no_close, stopped_early, examples}``;
    ``examples`` names up to ten series still behind and ``reasons`` counts why
    the ones still behind stayed behind (the ingest message, or none newer).
    ``no_close`` counts series whose provider sent the expected session with an empty close: that is the
    provider's gap, not a slow or throttled run, so it does not feed the miss streak (and is asked again next
    run); ``filled`` counts those whose close the backup provider supplied within the session's range.
    ``no_row`` counts series whose provider answered without error but sent no row for a session already
    2 days old (or two sessions behind): also its gap, so also not a miss; ``holes`` counts missing days inside series that
    have newer bars. The fill step patches both, and what it patches is taken out of the counts.
    """
    started = time.monotonic()
    _hourly_memo.clear()
    lagging = lagging_series(db, now)
    if ingest is None:
        from app.foundation.data_backbone.ingest import DataIngester

        ingester = DataIngester(db)

        def _ingest(symbol: str, start: str) -> dict[str, Any]:
            result = ingester.ingest_bar_prices(symbol, start_date=start)
            return {**result, "nan_close": list(getattr(ingester, "last_nan_close", []))}

        def _fill(symbol: str, day: date, row: dict[str, Any]) -> bool:
            return fill_missing_close(db, ingester, symbol, day, row)

        def _last_print(symbol: str, day: date, row: dict[str, Any]) -> bool:
            return fill_from_last_print(db, ingester, symbol, day, row)

        fill = fill or _fill
        last_print = last_print or _last_print

        if session_bars is None:
            session_bars = yahoo_session_bars

        ingest = _ingest

    report: dict[str, Any] = {
        "lagging": len(lagging), "tried": 0, "caught_up": 0, "still_lagging": 0, "no_close": 0, "no_row": 0, "holes": 0, "filled": 0, "filled_last_print": 0,
        "stopped_early": False, "examples": [], "reasons": {},
    }
    ordered = sorted(lagging.items())
    if ordered:  # start somewhere else each hour, so a run cut short does not keep retrying the same head of the list
        shift = (now or datetime.now(UTC)).hour * 97 % len(ordered)
        ordered = ordered[shift:] + ordered[:shift]
    misses = 0
    caught: set[str] = set()
    miss_syms: set[str] = set()
    nan_syms: set[str] = set()
    no_row_syms: set[str] = set()
    ref_day = (now or datetime.now(UTC)).astimezone(UTC).date()
    for symbol, (newest, expected) in ordered:
        if time.monotonic() - started > max_seconds:
            report["stopped_early"] = True
            break
        if misses >= MAX_MISS_STREAK:
            # 2026-12-02: yfinance answered ~500 Xetra series in a row with no new bar (and ~330 an hour
            # later): a provider that is slow or throttling. Stop asking; the next hourly run continues.
            report["stopped_early"] = True
            report["provider_slow"] = True
            break
        report["tried"] += 1
        start = (newest - timedelta(days=1)).isoformat()
        reason: str | None = None
        nan_days: list[str] = []
        try:
            result = ingest(symbol, start)
            if isinstance(result, dict):
                nan_days = [str(d) for d in result.get("nan_close") or []]
            if isinstance(result, dict) and result.get("success") is False:
                reason = str(result.get("message") or "no data").rsplit("): ", 1)[-1][:60]  # drop the fixed "pinned provider X failed (...)" prefix
        except Exception as exc:  # noqa: BLE001 - one series never stops the rest
            reason = f"error: {type(exc).__name__}"
            logger.warning("bar_catch_up: %s from %s failed: %s", symbol, start, exc)
            try:
                db.rollback()
            except Exception:  # noqa: BLE001
                pass
        after = _as_date(db.execute(text("SELECT MAX(ts) FROM bar_prices WHERE symbol = :s"), {"s": symbol}).scalar())
        if after is not None and after >= expected:
            report["caught_up"] += 1
            caught.add(symbol)
            misses = 0
        elif expected.isoformat() in nan_days:
            # The provider answered and has the session, only without a close: its gap, not a miss.
            nan_syms.add(symbol)
            report["no_close"] += 1
            report["reasons"]["session sent without a close"] = report["reasons"].get("session sent without a close", 0) + 1
            if len(report["examples"]) < 10:
                report["examples"].append(f"{symbol} {after or newest} < {expected} (no close)")
        elif reason is None and (
            (ref_day - expected).days >= FILL_AFTER_DAYS or sessions_behind(symbol, newest, expected) >= 2
        ):
            # The provider answered cleanly and has nothing for a session this old, or for two sessions in a row: its gap,
            # not a slow provider (one session behind is a late publication and stays a miss).
            no_row_syms.add(symbol)
            report["no_row"] += 1
            report["reasons"]["provider has no row for the session"] = report["reasons"].get("provider has no row for the session", 0) + 1
            if len(report["examples"]) < 10:
                report["examples"].append(f"{symbol} {after or newest} < {expected} (no row)")
        else:
            misses += 1
            miss_syms.add(symbol)
            report["still_lagging"] += 1
            key = reason or "provider returned no newer bar"
            report["reasons"][key] = report["reasons"].get(key, 0) + 1
            if len(report["examples"]) < 10:
                report["examples"].append(f"{symbol} {after or newest} < {expected}")
    clock = now or datetime.now(UTC)
    if session_bars is not None and (fill is not None or last_print is not None):
        try:
            holes = holes_in_recent_bars(db, clock)
        except Exception as exc:  # noqa: BLE001 - a failed hole scan leaves the lagging fill to run
            logger.warning("bar_catch_up: hole scan failed: %s", exc)
            holes = {}
        report["holes"] = sum(len(v) for v in holes.values())
        _fill_old_gaps(
            db, report, lagging, caught, holes, clock, miss_syms, nan_syms, no_row_syms, session_bars, fill, last_print,
        )
    logger.info("bar_catch_up: %s", report)
    return report


#: A session still missing this long after its day is the provider's gap, not a late publication (Yahoo's usual lag
#: is hours): only then is the backup close or the last traded price stored in its place.
FILL_AFTER_DAYS = 2


def _fill_old_gaps(
    db: Session, report: dict[str, Any], lagging: dict[str, tuple[date, date]], caught: set[str],
    holes: dict[str, list[date]], clock: datetime, miss_syms: set[str], nan_syms: set[str],
    no_row_syms: set[str], session_bars: Callable[[str, date], dict[str, Any] | None],
    fill: Callable[[str, date, dict[str, Any]], bool] | None,
    last_print: Callable[[str, date, dict[str, Any]], bool] | None,
) -> None:
    """Give every missing session older than two days a close: the series' expected session if it is still missing,
    and the holes before it. A true close first (backup provider, while its daily quota lasts), else the session's
    last traded price. The next Yahoo pull replaces either."""
    started = time.monotonic()
    today = clock.astimezone(UTC).date()
    todo: list[tuple[str, date, bool]] = [  # (symbol, day, is the series' expected session)
        (symbol, expected, True) for symbol, (_newest, expected) in lagging.items()
        if symbol not in caught and (today - expected).days >= FILL_AFTER_DAYS
    ]
    todo += [(symbol, day, False) for symbol, days in holes.items() for day in days]
    if not todo:
        return
    held = _held_symbols(db)
    backup_calls = 0
    for symbol, day, is_expected in sorted(todo, key=lambda item: (item[0] not in held, item[1], item[0])):
        if time.monotonic() - started > MAX_FILL_SECONDS:
            report["stopped_early"] = True
            return
        try:
            row = session_bars(symbol, day)
            if not row:
                continue  # no trading data for that day at all (a holiday the calendar does not know)
            done = False
            if fill is not None and backup_calls < MAX_FILLS_PER_RUN:
                backup_calls += 1
                if fill(symbol, day, row):
                    report["filled"] += 1
                    done = True
            if not done and last_print is not None and last_print(symbol, day, row):
                report["filled_last_print"] += 1
                done = True
            if done and is_expected:  # no longer behind: take it out of the counts the status reads
                if symbol in miss_syms:
                    report["still_lagging"] -= 1
                elif symbol in nan_syms:
                    report["no_close"] -= 1
                elif symbol in no_row_syms:
                    report["no_row"] -= 1
        except Exception as exc:  # noqa: BLE001 - a failed fill leaves the series for the next run
            logger.warning("bar_catch_up: fill of %s %s failed: %s", symbol, day, exc)
            try:
                db.rollback()
            except Exception:  # noqa: BLE001
                pass


def yahoo_session_bars(symbol: str, day: date) -> dict[str, Any] | None:
    """One session as Yahoo's hourly bars show it: ``{open, high, low, volume, close}`` (close = the last print), or None.

    A one-day window comes back empty from Yahoo for a European listing, and the daily row of a session without a
    close is missing or empty; the hourly bars of the last weeks still carry the day.
    """
    import yfinance as yf

    if symbol not in _hourly_memo:
        _hourly_memo[symbol] = yf.Ticker(symbol).history(period="1mo", interval="1h", auto_adjust=False)
    hours = _hourly_memo[symbol]
    if hours is None or hours.empty:
        return None
    day_rows = hours.loc[[stamp.date() == day for stamp in hours.index]]
    day_rows = day_rows[day_rows["Close"].notna()]
    if day_rows.empty:
        return None
    return {
        "open": float(day_rows["Open"].iloc[0]), "high": float(day_rows["High"].max()), "low": float(day_rows["Low"].min()),
        "volume": float(day_rows["Volume"].sum()), "close": float(day_rows["Close"].iloc[-1]),
    }


def _held_symbols(db: Session) -> set[str]:
    """Tickers of the real book and of every paper sleeve: the ones whose missing close matters first."""
    from app.foundation.models.entities import Holding, PaperHolding

    out: set[str] = set()
    for model in (Holding, PaperHolding):
        out |= {str(t).upper() for (t,) in db.query(model.ticker).filter(model.ticker.isnot(None), model.quantity > 0).distinct().all()}
    return out


def close_within_session(close: float | None, row: dict[str, Any], previous_close: float | None) -> bool:
    """A backup close is believed only when it lies inside the provider's own high-low of that session.

    ``row`` is what the primary provider sent for the day (open, high, low; its close was empty). The close must also be
    within :data:`FILL_MAX_JUMP` of the previous stored close.
    """
    try:
        low, high = float(row["low"]), float(row["high"])
        value = float(close)  # type: ignore[arg-type]
    except (KeyError, TypeError, ValueError):
        return False
    if not (value > 0 and low > 0 and high >= low) or any(x != x for x in (low, high, value)):
        return False
    if not (low * (1 - FILL_RANGE_SLACK) <= value <= high * (1 + FILL_RANGE_SLACK)):
        return False
    if previous_close and abs(value / previous_close - 1) > FILL_MAX_JUMP:
        return False
    return True


def fill_from_last_print(db: Session, ingester: Any, symbol: str, day: date, row: dict[str, Any]) -> bool:
    """Store *day*'s bar with the session's last traded price as its close, tagged :data:`LAST_PRINT_PROVIDER`.

    For a session Yahoo has no close for and the backup provider could not fill. The last hourly print is the last
    continuous trade, so it can differ a little from the closing auction; it is believed only near the last stored
    close, and replaced by the real close when Yahoo publishes it.
    """
    return _store_filled_bar(db, ingester, symbol, day, row, row.get("close"), LAST_PRINT_PROVIDER)


def _store_filled_bar(
    db: Session, ingester: Any, symbol: str, day: date, row: dict[str, Any], close: Any, provider: str,
) -> bool:
    prev = db.execute(
        text("SELECT close, currency FROM bar_prices WHERE symbol = :s AND ts < :d ORDER BY ts DESC LIMIT 1"),
        {"s": symbol, "d": datetime.combine(day, datetime.min.time())},
    ).first()
    if prev is None or not close_within_session(close, row, float(prev[0])):
        return False
    frame = pd.DataFrame([{
        "symbol": symbol, "ts": pd.Timestamp(day).tz_localize("UTC"), "open": row.get("open"), "high": row.get("high"),
        "low": row.get("low"), "close": float(close), "volume": row.get("volume") or 0,
        "currency": prev[1], "provider": provider,
    }])
    ingester._upsert_bars(frame, provider)
    db.commit()
    logger.info("bar_catch_up: %s %s closed at %s from %s (primary provider sent no close)", symbol, day, close, provider)
    return True


def fill_missing_close(db: Session, ingester: Any, symbol: str, day: date, row: dict[str, Any]) -> bool:
    """Store *day*'s bar with the backup provider's close, tagged with that provider; ``False`` when not believed.

    The bar's open, high, low and volume are the primary provider's. The next ingest from the primary provider
    overwrites the bar (``ON CONFLICT (symbol, ts) DO UPDATE``) as soon as it publishes a real close.
    """
    if not row:
        return False
    result = ingester.registry.get_price_history(
        symbol, start=day.isoformat(), end=(day + timedelta(days=1)).isoformat(), provider=FILL_PROVIDER,
    )
    if not result.get("ok"):
        return False
    close = None
    for item in result.get("data") or []:
        if _as_date(item.get("date") or item.get("timestamp")) == day:
            close = item.get("close")
    return _store_filled_bar(db, ingester, symbol, day, row, close, FILL_PROVIDER)


#: A ``split_unadjusted`` series is re-pulled again once its last re-pull is this old.
QUARANTINE_RETRY_AFTER = timedelta(hours=20)


def retry_split_quarantines(
    db: Session,
    *,
    now: datetime | None = None,
    repull: Callable[[str, str | None], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Re-pull each ``split_unadjusted`` series once a day; a clean re-pull lifts the quarantine.

    The weekly re-pull reaches a series only six days after its last full
    pull, so a split signature from one bad provider answer (SN and INFO on
    2026-11-19, clean again the same morning) kept the name out of the
    universe for about ten days. Returns ``{retried, cleared, still}``.
    """
    from app.foundation.models.entities import BarSeriesMeta

    now = now or datetime.now(UTC)
    cutoff = now - QUARANTINE_RETRY_AFTER
    if repull is None:
        from app.foundation.data_backbone.ingest import DataIngester

        ingester = DataIngester(db)

        def _repull(symbol: str, provider: str | None) -> dict[str, Any]:
            return ingester.repull_series(symbol, provider=provider)

        repull = _repull
    report: dict[str, Any] = {"retried": 0, "cleared": [], "still": []}
    pins = db.query(BarSeriesMeta).filter(BarSeriesMeta.quarantine_reason == "split_unadjusted").all()
    for pin in pins:
        updated = pin.updated_at
        if updated is not None and updated.tzinfo is None:
            updated = updated.replace(tzinfo=UTC)
        if updated is not None and updated > cutoff:
            continue
        symbol, provider = pin.symbol, pin.provider
        report["retried"] += 1
        try:
            repull(symbol, provider)
        except Exception as exc:  # noqa: BLE001 - one series never stops the rest
            logger.warning("bar_catch_up: re-pull of quarantined %s failed: %s", symbol, exc)
            try:
                db.rollback()
            except Exception:  # noqa: BLE001
                pass
        db.expire_all()
        after = db.get(BarSeriesMeta, symbol)
        if after is not None and after.quarantine_reason is None:
            report["cleared"].append(symbol)
        else:
            report["still"].append(symbol)
    if report["retried"]:
        logger.info("bar_catch_up: quarantine retry %s", report)
    return report
