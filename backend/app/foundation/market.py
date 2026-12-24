import contextvars
import json
import logging
import math
from datetime import UTC, date, datetime, timedelta
from decimal import InvalidOperation
from typing import Any

from sqlalchemy.orm import Session

from app.foundation.models.entities import Fundamental, MacroIndicator, PriceCache
from app.foundation.data_backbone.bars import BarStore
from app.foundation.fundamentals_context import (  # noqa: F401 - has_fundamentals_content is re-exported
    _FUNDAMENTALS_LABEL_KEYS,
    has_fundamentals_content,
)
from app.foundation.providers.registry import ProviderRegistry, build_provider_registry
from app.foundation.providers.utils import canonical_symbol
from app.foundation.settings import get_public_settings


logger = logging.getLogger(__name__)

QUOTE_TTL = timedelta(minutes=15)
HISTORY_TTL = timedelta(hours=24)
FUNDAMENTALS_TTL = timedelta(days=7)
MACRO_TTL = timedelta(hours=24)

# Bar-history vintage tolerance (audit F16/F21): how old the NEWEST bar may be
# before the series is flagged stale. Public setting "history_stale_days",
# clamped at the read site.
_HISTORY_STALE_DAYS_DEFAULT = 7
_STALE_DAYS_MIN = 1
_STALE_DAYS_MAX = 30


def _history_stale_days(db: Session) -> int:
    """Clamped ``history_stale_days`` public setting (calendar days)."""
    raw = get_public_settings(db).get("history_stale_days", _HISTORY_STALE_DAYS_DEFAULT)
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return _HISTORY_STALE_DAYS_DEFAULT
    return max(_STALE_DAYS_MIN, min(_STALE_DAYS_MAX, value))


def _bar_ts(value: Any) -> datetime:
    """A ``bar_prices.ts`` as a datetime: PostgreSQL hands one over, SQLite the stored text."""
    return value if isinstance(value, datetime) else datetime.fromisoformat(str(value))


def _to_utc(ts: Any) -> Any:
    """Normalise a naive timestamp to UTC (SQLite drops tzinfo on storage)."""
    if getattr(ts, "tzinfo", None) is None:
        return ts.replace(tzinfo=UTC)
    return ts.astimezone(UTC)


def _is_fresh(fetched_at: datetime, ttl: timedelta) -> bool:
    if fetched_at.tzinfo is None:
        fetched_at = fetched_at.replace(tzinfo=UTC)
    return fetched_at >= datetime.now(UTC) - ttl


def quote(db: Session, ticker: str) -> dict[str, Any]:
    ticker = ticker.upper()
    cached = (
        db.query(PriceCache)
        .filter(PriceCache.ticker == ticker)
        .order_by(PriceCache.date.desc(), PriceCache.fetched_at.desc())
        .first()
    )
    if cached and _is_fresh(cached.fetched_at, QUOTE_TTL):
        return {
            "ticker": ticker,
            "price": float(cached.close),
            "currency": cached.currency,
            "source": cached.source,
            "stale": False,
            "as_of": cached.fetched_at.isoformat() if cached.fetched_at else None,
        }

    live_result = build_provider_registry(db).get_quote(ticker)
    live = live_result.get("data") if live_result.get("ok") else None
    if live and _is_valid_close(live.get("close")):
        dead = _dead_quote_bar(db, ticker, live)
        if dead is not None:
            return dead
        _upsert_price(db, ticker, live)
        return {
            "ticker": ticker,
            "price": float(live["close"]),
            "currency": live.get("currency") or _resolve_quote_currency(db, ticker),
            "source": live.get("source", live_result.get("provider", "provider")),
            "stale": False,
            "as_of": datetime.now(UTC).isoformat(),
            "message": "; ".join(live_result.get("quality", {}).get("warnings", [])) or None,
        }
    if cached:
        return {
            "ticker": ticker,
            "price": float(cached.close),
            "currency": cached.currency,
            "source": cached.source,
            "stale": True,
            "as_of": cached.fetched_at.isoformat() if cached.fetched_at else None,
            "message": "Returning cached quote because live market data is unavailable.",
        }
    return {
        "ticker": ticker,
        "price": None,
        "currency": "EUR",
        "source": "unavailable",
        "stale": True,
        "message": "; ".join(live_result.get("quality", {}).get("warnings", [])) or "No quote is cached and live market data is unavailable.",
    }


#: A live quote with no volume that sits this far from the newest stored bar is a stale flat line, not a price.
DEAD_QUOTE_DEVIATION = 0.02
#: ... judged against a bar no older than this.
DEAD_QUOTE_BAR_DAYS = 7


def _dead_quote_bar(db: Session, ticker: str, live: dict[str, Any]) -> dict[str, Any] | None:
    """The newest stored bar as the quote, when Yahoo's live quote is a flat line with no volume.

    2026-12-21: Yahoo's LWLD.PA quote sat at 5.526 with zero volume for days while the fund traded at about 5.15
    (bars and the broker agree), so the held fund was valued about 7 % too high. A zero-volume quote more than
    :data:`DEAD_QUOTE_DEVIATION` away from a bar from the last :data:`DEAD_QUOTE_BAR_DAYS` days is not cached or
    returned; the bar's close is, marked stale. Without a recent bar there is nothing to judge it by and the quote stands.
    """
    try:
        volume = live.get("volume")
        if volume is None or float(volume) != 0.0:
            return None
        price = float(live["close"])
        bars = BarStore(db).get_bars(ticker, start=datetime.now(UTC) - timedelta(days=DEAD_QUOTE_BAR_DAYS))
        if bars is None or bars.empty:
            return None
        last = bars.iloc[-1]
        bar_close = float(last["close"])
    except (TypeError, ValueError, KeyError):
        return None
    if not (bar_close > 0 and abs(price / bar_close - 1) > DEAD_QUOTE_DEVIATION):
        return None
    logger.warning("quote %s: live %s has no volume and is %.1f%% from the last bar %s; using the bar", ticker, price, (price / bar_close - 1) * 100, bar_close)
    return {
        "ticker": ticker,
        "price": bar_close,
        "currency": last.get("currency") or live.get("currency") or _resolve_quote_currency(db, ticker),
        "source": str(last.get("provider") or "bar"),
        "stale": True,
        "as_of": str(last["ts"]),
        "message": f"Live quote {price:g} had no volume and was {abs(price / bar_close - 1):.0%} from the last bar; showing the bar close.",
    }


def _resolve_quote_currency(db: Session, ticker: str) -> str:
    from app.foundation.data_backbone.listing_currency import resolve_quote_currency

    return resolve_quote_currency(db, ticker)


class DividendReadError(RuntimeError):
    """No provider could be read (as opposed to a provider that knows the instrument pays nothing)."""


def dividend_history(
    db: Session, ticker: str, start: date, *, strict: bool = False, registry: ProviderRegistry | None = None
) -> list[dict[str, Any]]:
    """Cash distributions per share, in the listing's currency, with ex-date on or after ``start``.

    ``[{"ex_date": "YYYY-MM-DD", "amount": float}]``; empty when no provider
    knows (an accumulating fund has none). With ``strict`` a failed read raises :class:`DividendReadError`
    instead of reading as "pays nothing", for a caller that must tell the two apart (the dividend calendar).
    With ``registry`` (built once by a caller that reads several tickers at once) ``db`` is not touched, so the
    call is safe on another thread.
    """
    registry = registry or build_provider_registry(db)
    result = registry.get_dividends(ticker.upper(), start.isoformat())
    if result.get("ok"):
        return list(result.get("data") or [])
    if strict:
        raise DividendReadError(str(result.get("message") or "dividend read failed"))
    return []


#: When set (an ISO date), :func:`history` drops bars dated after it. The Discover stage cache sets it
#: while computing a stage for a key dated D, so a result stored under D never contains a later,
#: possibly partial, bar (plan 2026-11-12, WP6).
history_as_of: contextvars.ContextVar[str | None] = contextvars.ContextVar("history_as_of", default=None)


#: Bars stored as a stand-in until the provider's own close arrives (``bar_catch_up.LAST_PRINT_PROVIDER``). Fine for a
#: price display; evidence readers pass ``final_only=True`` so an outcome is never scored on a placeholder.
PROVISIONAL_PROVIDERS = frozenset({"yahoo_last_print"})


def history(
    db: Session, ticker: str, days: int = 365, allow_live: bool = True, *, final_only: bool = False
) -> list[dict[str, Any]]:
    """OHLCV history for ``ticker`` as :func:`_history_rows` returns it, capped at ``history_as_of`` when set.

    ``final_only`` drops bars from :data:`PROVISIONAL_PROVIDERS` (the evidence readers: forward lab, trade check,
    Discover resolution)."""
    if not (ticker or "").strip():
        return []  # no symbol: never ask the provider chain for ""
    # Bars and the cache sit under the bare symbol; the providers get the spelling the caller used (EOD wants
    # "AAPL.US", so stripping it for them would break the fallback when yfinance is down).
    provider_symbol = (ticker or "").strip().upper()
    ticker = canonical_symbol(ticker)
    rows = _history_rows(db, ticker, days=days, allow_live=allow_live, provider_symbol=provider_symbol)
    if final_only:
        rows = [r for r in rows if r.get("source") not in PROVISIONAL_PROVIDERS]
    cap = history_as_of.get()
    if cap is None:
        return rows
    return [r for r in rows if str(r.get("date"))[:10] <= cap]


def _history_rows(
    db: Session, ticker: str, days: int = 365, allow_live: bool = True, provider_symbol: str | None = None
) -> list[dict[str, Any]]:
    """Return cached/live OHLCV history for ``ticker``.

    When ``allow_live`` is ``False`` the synchronous provider fallback is
    skipped entirely: only cached bars/prices are returned (possibly empty or
    stale). Callers that run in a request path over many symbols should pass
    ``allow_live=False`` to avoid a per-symbol live fetch that can hang.
    """
    ticker = ticker.upper()
    cutoff = date.today() - timedelta(days=days)

    # Check bar_prices hypertable first (highest-fidelity source).
    bars = BarStore(db).get_bar_rows(
        symbol=ticker,
        start=datetime.combine(cutoff, datetime.min.time()),
    )
    if bars:
        try:
            # Vintage check (audit F16/F21): stale iff the NEWEST bar is older than
            # history_stale_days. All rows in one call share the flag. This is a
            # data-vintage concept — deliberately NOT the PriceCache fetch-recency
            # TTL (_is_fresh/HISTORY_TTL) used below; do not "align" them.
            newest_ts = _to_utc(_bar_ts(bars[-1][0]))  # rows come oldest first
            is_stale = datetime.now(UTC) - newest_ts > timedelta(days=_history_stale_days(db))
            return [
                {
                    "date": _bar_ts(ts).date(),
                    "open": float(open_) if open_ is not None else None,
                    "high": float(high) if high is not None else None,
                    "low": float(low) if low is not None else None,
                    "close": float(close),
                    "volume": float(volume) if volume is not None else None,
                    "source": provider or "bar_prices",
                    "stale": is_stale,
                }
                for ts, open_, high, low, close, volume, _currency, provider in bars
            ]
        except (ValueError, TypeError) as exc:  # an unreadable stored row: fall back to the price cache
            logger.error("history: unreadable bars for %s: %s", ticker, exc)

    # Fetch-recency TTL for cached quotes — measures when we last FETCHED, not
    # how old the price vintage is (the bar branch above owns vintage).
    cached = (
        db.query(PriceCache)
        .filter(PriceCache.ticker == ticker, PriceCache.date >= cutoff)
        .order_by(PriceCache.date.asc())
        .all()
    )
    if cached and _is_fresh(max(row.fetched_at for row in cached), HISTORY_TTL):
        return [_price_to_dict(row, stale=False) for row in cached]

    if not allow_live:
        # Cache-only path: never trigger a synchronous provider fetch.
        return [_price_to_dict(row, stale=True) for row in cached]

    from app.foundation.data_backbone.fetch_misses import clear_miss, is_definitive_miss, recently_missed, record_miss

    missed_at = _live_history_misses.get(ticker)
    if missed_at is not None and datetime.now(UTC) - missed_at < _LIVE_MISS_RETRY:
        return [_price_to_dict(row, stale=True) for row in cached]
    if recently_missed(db, ticker)[0]:
        return [_price_to_dict(row, stale=True) for row in cached]

    registry = build_provider_registry(db)
    live_result = registry.get_history(ticker, days=days)
    if not live_result.get("ok") and provider_symbol and provider_symbol != ticker:
        # The bare symbol is what most providers read; EOD wants the "AAPL.US" spelling the caller used.
        live_result = registry.get_history(provider_symbol, days=days)
    live = live_result.get("data") if live_result.get("ok") else None
    if not live:
        _live_history_misses[ticker] = datetime.now(UTC)
        error = str(live_result.get("error") or "")
        if is_definitive_miss(error):
            record_miss(db, ticker, "no history from the providers")
    else:
        _live_history_misses.pop(ticker, None)
        clear_miss(db, ticker)
    if live:
        reported = next((i.get("currency") for i in reversed(live) if i.get("currency")), None)
        if reported:
            from app.foundation.data_backbone.listing_currency import record_listing_currency

            record_listing_currency(db, ticker, reported, f"{live[-1].get('source') or 'provider'}_metadata")
        _upsert_prices(db, ticker, live, commit=False)
        db.commit()
        refreshed = (
            db.query(PriceCache)
            .filter(PriceCache.ticker == ticker, PriceCache.date >= cutoff)
            .order_by(PriceCache.date.asc())
            .all()
        )
        return [_price_to_dict(row, stale=False) for row in refreshed]
    return [_price_to_dict(row, stale=True) for row in cached]


# Per-process memo of catch-up attempts, so a symbol the providers no longer
# serve (delisted, renamed) costs one live call per window, not one per read.
_BAR_REFRESH_RETRY = timedelta(hours=6)
_bar_refresh_attempts: dict[str, datetime] = {}


# Per-process memo of live history fetches that returned nothing: a symbol no
# provider serves (11-11: ~190 German ETFs) cost one 1-2 s provider chain per
# *read*, four or more times per Discover run. One miss per window instead.
_LIVE_MISS_RETRY = timedelta(hours=6)
_live_history_misses: dict[str, datetime] = {}


def refresh_stale_bars(db: Session, ticker: str, max_age_days: float = 3.0) -> bool:
    """Catch a ``bar_prices`` series up when its newest bar is too old.

    :func:`history` serves stored bars without a live fetch whenever any
    exist (audit M2 kept provider calls out of that read path). A series
    that nothing re-ingests therefore freezes. On prod ``USDEUR=X`` stopped
    at 2026-09-01, so Discover restated three weeks of benchmark returns at
    one flat rate, and outcome resolution would have kept USD returns
    unconverted. Nightly jobs that need a current reference series call
    this before reading it.

    Returns True when new bars were written. A symbol with no stored bars
    is left to :func:`history`'s own live fallback.
    """
    ticker = ticker.upper()
    latest = BarStore(db).get_latest_bar(ticker)
    if latest is None or latest.get("ts") is None:
        return False
    raw_ts = latest["ts"]
    if isinstance(raw_ts, str):  # SQLite returns raw-SQL timestamps as text
        raw_ts = datetime.fromisoformat(raw_ts)
    newest = _to_utc(raw_ts)
    now = datetime.now(UTC)
    if now - newest <= timedelta(days=max_age_days):
        return False
    last_try = _bar_refresh_attempts.get(ticker)
    if last_try is not None and now - last_try < _BAR_REFRESH_RETRY:
        return False
    _bar_refresh_attempts[ticker] = now

    from app.foundation.data_backbone.ingest import DataIngester

    start = (newest.date() - timedelta(days=1)).isoformat()
    try:
        result = DataIngester(db).ingest_bar_prices(ticker, start_date=start)
    except Exception as exc:
        logger.warning("refresh_stale_bars: %s catch-up from %s failed: %s", ticker, start, exc)
        return False
    if not result.get("success"):
        logger.info("refresh_stale_bars: %s still stale since %s (%s)", ticker, newest.date(), result.get("message"))
        return False
    return True


def usd_per_unit_by_date(
    db: Session, currency: str, days: int = 365 * 3 + 30, *, allow_live: bool = True,
) -> dict[str, float] | None:
    """``{YYYY-MM-DD: USD per 1 unit of currency}`` from the ``USD<ccy>=X`` bars.

    The same pair Discover already ingests for its benchmark restatement
    (inverted here), caught up first so a frozen series is not forward-filled.
    Request paths pass ``allow_live=False`` (see :func:`history`). ``None`` for
    USD itself or when no rate is available.
    """
    ccy = currency.upper()
    if ccy == "USD":
        return None
    symbol = f"USD{ccy}=X"
    try:
        if allow_live:
            # A request path (allow_live=False) reads the stored rates only: the
            # nightly jobs keep them current (plan 2026-10-14, E3).
            refresh_stale_bars(db, symbol)
        rows = history(db, symbol, days=days, allow_live=allow_live)
    except Exception as exc:
        logger.warning("usd_per_unit_by_date: %s unavailable: %s", symbol, exc)
        return None
    rates: dict[str, float] = {}
    for row in rows or []:
        close = row.get("close")
        try:
            value = float(close) if close is not None else 0.0
        except (TypeError, ValueError):
            continue
        if value > 0:
            rates[str(row.get("date"))[:10]] = 1.0 / value
    return rates or None


def latest_cached_close(db: Session, symbol: str) -> float | None:
    """Return the most recent cached close for *symbol*, or None.

    Uses cached bars only (``allow_live=False``) — callers in write/loop
    paths (discovery prediction ledger, advisor recommendations) must not
    trigger a per-symbol live fetch.
    """
    try:
        rows = history(db, symbol, days=30, allow_live=False)
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("price lookup failed for %s: %s", symbol, exc)
        return None
    for row in reversed(rows):
        close = row.get("close")
        if close is not None:
            return float(close)
    return None


def ohlcv_frame(db: Session, tickers: list[str], start_date: str, end_date: str) -> Any:
    """Build a FinRL-shaped OHLCV DataFrame (date/open/high/low/close/volume/tic)
    via ``history()`` — provider-chain fallback + caching — instead of
    finrl's own ``YahooDownloader``.

    ``YahooDownloader.fetch_data()`` is unconditionally broken against this
    app's yfinance version on two independent fronts: it calls
    ``yf.download(..., proxy=proxy)``, a kwarg yfinance 1.4.1 removed
    entirely, AND even past that, expects an 8-flat-column return shape
    that modern yfinance no longer produces (it now returns a MultiIndex
    frame). finrl is dormant upstream — patching around one yfinance
    version drift just to hit the next isn't a bounded fix.

    Lives here, not in ``quant_rl`` (its only consumer): ``quant_rl`` is a
    foundation-shaped package the decision loop imports (Track D2's
    ``advisor.rl_training``), and an ``app.foundation.market`` edge from
    inside ``quant_rl`` would merge it into the decision loop's existing
    import-cycle SCC the moment ``advisor`` started consuming it —
    confirmed via ``check_no_new_cycles.py``. Callers fetch here and pass
    the result into ``quant_rl.envs.build_env``.

    Output columns match ``YahooDownloader``'s own documented shape so
    FinRL's own ``FeatureEngineer.preprocess_data``/``data_split`` work
    identically on the result.
    """
    import pandas as pd

    start = date.fromisoformat(start_date)
    end = date.fromisoformat(end_date)
    # history()'s `days` is "how far back from TODAY", not the span between
    # start/end — a training window years in the past still needs `days` to
    # reach all the way back to `start`.
    days = max((date.today() - start).days, 1) + 5  # small buffer

    rows: list[dict[str, Any]] = []
    for ticker in tickers:
        bars = history(db, ticker, days=days, allow_live=True)
        for bar in bars:
            bar_date = bar["date"]
            if isinstance(bar_date, str):
                bar_date = date.fromisoformat(bar_date)
            if not (start <= bar_date < end):
                continue
            rows.append({
                "date": bar_date.strftime("%Y-%m-%d"),
                "open": bar.get("open") if bar.get("open") is not None else bar["close"],
                "high": bar.get("high") if bar.get("high") is not None else bar["close"],
                "low": bar.get("low") if bar.get("low") is not None else bar["close"],
                "close": bar["close"],
                "volume": bar.get("volume") or 0.0,
                "tic": ticker,
            })

    if not rows:
        raise ValueError(
            f"No price history available for {tickers} in [{start_date}, {end_date})"
        )
    return pd.DataFrame(rows)


def fundamentals(db: Session, ticker: str, *, refresh_ahead: timedelta | None = None) -> dict[str, Any]:
    """Fundamentals for *ticker*, from the 7-day cache or a live fetch.

    *refresh_ahead* fetches again a cached row that would expire within that span. The
    nightly prefetch passes a day: a row fetched by a 10:00 run otherwise expires after
    the 01:00 prefetch a week later and is fetched live inside the next run (240 names,
    223 s in run b5a132a4, 2026-11-19).
    """
    ticker = ticker.upper()
    ttl = FUNDAMENTALS_TTL - refresh_ahead if refresh_ahead else FUNDAMENTALS_TTL
    cached = db.query(Fundamental).filter(Fundamental.ticker == ticker).one_or_none()
    # Universe screening (discover/universe.py:_persist_fundamentals_batch)
    # writes a shallow {market_cap, volume, name}-only payload tagged with
    # this source to avoid a per-symbol live fetch during the ~200-symbol
    # breadth screen. That stub must never satisfy the freshness check below
    # — otherwise a real fetch (pe/pb/roe/de_ratio/revenue_growth) never runs
    # for the FUNDAMENTALS_TTL window, and every candidate that passed
    # through the screener scores as fundamentals-neutral for a week.
    is_shallow_screen_stub = cached is not None and cached.source == "universe_screen"
    # A yfinance payload from before the leverage fields (2026-11-10) is
    # fetched again once, so net debt / EBITDA appears without a week's wait.
    is_old_shape = cached is not None and cached.source == "yfinance" and '"ebitda"' not in (cached.data_json or "")
    if (
        cached
        and not is_shallow_screen_stub
        and not is_old_shape
        and _is_fresh(cached.fetched_at, ttl)
    ):
        return {
            "ticker": ticker,
            "data": json.loads(cached.data_json or "{}"),
            "source": cached.source,
            "stale": False,
        }
    live_result = build_provider_registry(db).get_fundamentals(ticker)
    live_data = live_result.get("data") if live_result.get("ok") else None
    if live_data and not has_fundamentals_content(live_data):
        live_data = None  # an unknown ticker: store nothing
    if live_data:
        from app.foundation.fundamentals_context import apply_range_checks

        live_data = apply_range_checks(dict(live_data))
    if live_data:
        if cached is None:
            cached = Fundamental(ticker=ticker)
            db.add(cached)
        cached.data_json = json.dumps(live_data, default=str)
        cached.source = live_result.get("provider", "provider")
        cached.fetched_at = datetime.now(UTC)
        cached.stale = False
        db.commit()
        return {
            "ticker": ticker,
            "data": live_data,
            "source": live_result.get("provider", "provider"),
            "stale": False,
            "message": "; ".join(live_result.get("quality", {}).get("warnings", [])) or None,
        }
    if cached:
        return {
            "ticker": ticker,
            "data": json.loads(cached.data_json or "{}"),
            "source": cached.source,
            "stale": True,
            "message": "Returning cached fundamentals because live data is unavailable.",
        }
    return {
        "ticker": ticker,
        "data": {},
        "source": "unavailable",
        "stale": True,
        "message": "; ".join(live_result.get("quality", {}).get("warnings", [])) or "No fundamentals are cached and live data is unavailable.",
    }


def provider_status(db: Session) -> list[dict[str, Any]]:
    return build_provider_registry(db).status()


def macro_indicators(db: Session) -> list[dict[str, Any]]:
    """The latest row of each stored macro series, newest first.

    No zero-valued fallback rows (plan 2026-10-12, D11): with nothing stored
    this returns ``[]`` and callers show "unavailable". Latest per series, not
    the 25 newest rows: €STR is stored daily and would crowd out the rest.
    """
    from sqlalchemy import func

    latest = (
        db.query(MacroIndicator.name, MacroIndicator.source, func.max(MacroIndicator.date).label("d"))
        .filter(MacroIndicator.source != "fallback")
        .group_by(MacroIndicator.name, MacroIndicator.source)
        .subquery()
    )
    rows = (
        db.query(MacroIndicator)
        .join(latest, (MacroIndicator.name == latest.c.name) & (MacroIndicator.source == latest.c.source)
              & (MacroIndicator.date == latest.c.d))
        .order_by(MacroIndicator.date.desc())
        .limit(40)
        .all()
    )
    if not rows:
        return []
    # Per series: one fresh series must not hide another whose refresh has
    # been failing for weeks (plan 2026-10-14, L3).
    return [_macro_to_dict(row, stale=not _is_fresh(row.fetched_at, MACRO_TTL)) for row in rows]


def _is_valid_close(value: Any) -> bool:
    """
    Determines whether a value is suitable for caching as a close price.
    
    Returns true if the value is non-null and can be converted to a finite number,
    false otherwise.
    """
    if value is None:
        return False
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError, InvalidOperation):
        return False


def _upsert_price(
    db: Session, ticker: str, item: dict[str, Any], *, commit: bool = True, record_currency: bool = True
) -> None:
    """
    Upsert a price record, skipping if the close value is invalid.
    
    Parameters:
        ticker (str): The stock ticker symbol.
        item (dict[str, Any]): Price data with required "close" and "date" fields; optionally includes "open", "high", "low", "volume", "source", and "currency".
        commit (bool, optional): Whether to commit the transaction immediately. Defaults to True.
    """
    if not _is_valid_close(item.get("close")):
        return
    row = (
        db.query(PriceCache.currency)
        .filter(PriceCache.ticker == ticker, PriceCache.date == item["date"])
        .one_or_none()
    )
    reported = item.get("currency")
    if reported and record_currency:
        from app.foundation.data_backbone.listing_currency import record_listing_currency

        record_listing_currency(db, ticker, reported, f"{item.get('source') or 'provider'}_metadata")
    if row is None:
        from app.foundation.data_backbone.listing_currency import resolve_quote_currency

        # A history row without a currency used to be stored as "EUR"
        # (AAPL, SHEL.L): resolve it like every other reader does.
        currency = reported or resolve_quote_currency(db, ticker)
    else:
        currency = reported or row.currency
    _write_price_rows(db, [{
        "ticker": ticker,
        "date": _as_date(item["date"]) or item["date"],
        "open": item.get("open"),
        "high": item.get("high"),
        "low": item.get("low"),
        "close": item["close"],
        "volume": item.get("volume"),
        "source": item.get("source", "unknown"),
        "currency": currency,
        "fetched_at": datetime.now(UTC),
        "stale": False,
    }])
    if commit:
        db.commit()


def _write_price_rows(db: Session, rows: list[dict[str, Any]]) -> int:
    """Insert or update ``price_cache`` rows in one statement, oldest date first; returns how many were accepted.

    Two requests reading the same ticker at once both saw a date as new, and the loser failed on
    ``uq_price_cache_ticker_date`` or deadlocked (three API errors, week of 2026-12-09). The conflict clause
    makes the second writer update, and the date order makes both lock the rows in the same order.
    """
    # A price from the future would be a look-ahead leak in every backtest and score that reads it: refuse it.
    # One day of slack, because an Asian exchange can already be on tomorrow's date.
    latest = datetime.now(UTC).date() + timedelta(days=1)
    refused = [r for r in rows if (_as_date(r["date"]) or latest) > latest]
    if refused:
        logger.warning("price_cache: refused %d future-dated row(s) for %s", len(refused), refused[0]["ticker"])
        rows = [r for r in rows if r not in refused]
    if not rows:
        return 0
    if db.get_bind().dialect.name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    else:
        from sqlalchemy.dialects.sqlite import insert  # type: ignore[assignment]
    stmt = insert(PriceCache)
    stmt = stmt.on_conflict_do_update(
        index_elements=["ticker", "date"],
        set_={key: stmt.excluded[key] for key in rows[0] if key not in ("ticker", "date")},
    )
    db.execute(stmt, sorted(rows, key=lambda r: str(r["date"])))
    return len(rows)


def _as_date(value: Any) -> date | None:
    """A bar's calendar date from a ``date``, ``datetime``/Timestamp or ISO string."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None
    return None


def _upsert_prices(
    db: Session, ticker: str, items: list[dict[str, Any]], *, commit: bool = True,
) -> int:
    """Batch form of :func:`_upsert_price` for one ticker's whole history.

    The per-bar form issued one SELECT per bar (~1,250 for a 5-year symbol) plus
    a currency lookup per new row. This issues one SELECT for the stored rows of
    the date range and one bulk upsert, and resolves the quote currency once.

    The stored result matches the sequential loop: invalid closes are skipped,
    a repeated date keeps its last item, and a known date keeps its stored
    currency unless the provider reports one. Like ``_upsert_price(...,
    record_currency=False)`` it does not touch the listing currency; ``history``
    records the provider-reported one itself. Returns the number of rows written.

    *ticker* must already be upper-cased (``history`` does that).
    """
    by_date: dict[date, dict[str, Any]] = {}
    for item in items:
        if not _is_valid_close(item.get("close")):
            continue
        bar_date = _as_date(item.get("date"))
        if bar_date is None:
            # An unrecognised date shape: keep the per-bar path's behaviour for it.
            _upsert_price(db, ticker, item, commit=False)
            continue
        by_date[bar_date] = item  # last item for a date wins, as a sequential loop would
    if not by_date:
        if commit:
            db.commit()
        return 0

    fetched_at = datetime.now(UTC)
    default_currency: str | None = None

    def _row(item: dict[str, Any], stored_currency: str | None) -> dict[str, Any]:
        nonlocal default_currency
        reported = item.get("currency")
        currency = reported or stored_currency
        if currency is None:
            if default_currency is None:
                from app.foundation.data_backbone.listing_currency import resolve_quote_currency

                # A history row without a currency used to be stored as "EUR"
                # (AAPL, SHEL.L): resolve it like every other reader does.
                default_currency = resolve_quote_currency(db, ticker)
            currency = default_currency
        return {
            "open": item.get("open"),
            "high": item.get("high"),
            "low": item.get("low"),
            "close": item["close"],
            "volume": item.get("volume"),
            "source": item.get("source", "unknown"),
            "currency": currency,
            "fetched_at": fetched_at,
            "stale": False,
        }

    stored: dict[date, str | None] = {
        row.date: row.currency
        for row in db.query(PriceCache.date, PriceCache.currency).filter(
            PriceCache.ticker == ticker,
            PriceCache.date >= min(by_date),
            PriceCache.date <= max(by_date),
        )
    }
    written = _write_price_rows(db, [
        {"ticker": ticker, "date": bar_date, **_row(item, stored.get(bar_date))}
        for bar_date, item in by_date.items()
    ])
    if commit:
        db.commit()
    return written


def _price_to_dict(row: PriceCache, stale: bool) -> dict[str, Any]:
    return {
        "date": row.date,
        "open": float(row.open) if row.open is not None else None,
        "high": float(row.high) if row.high is not None else None,
        "low": float(row.low) if row.low is not None else None,
        "close": float(row.close),
        "volume": float(row.volume) if row.volume is not None else None,
        "source": row.source,
        "currency": row.currency,
        "stale": stale or row.stale,
    }


def _macro_to_dict(row: MacroIndicator, stale: bool) -> dict[str, Any]:
    return {
        "name": row.name,
        "value": float(row.value),
        "date": row.date,
        "source": row.source,
        "stale": stale or row.stale,
    }
