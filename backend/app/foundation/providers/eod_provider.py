"""EOD Historical Data provider for deep equity history."""

import threading
from datetime import UTC, datetime
from typing import Any

import httpx

from app.foundation.providers.base import MarketDataProvider, provider_result
from app.foundation.providers.rate_limiter import RateLimitConfig, get_shared_limiter

# EODHD's exchange codes mostly match yfinance's suffixes (.PA, .MC, .AS, .BR,
# .CO, .ST, .HE, .VI, .LS, .IR, .TO all pass through unchanged, and a bare US
# symbol defaults to US), but Xetra/Germany is the one confirmed mismatch:
# yfinance uses ".DE", EODHD uses ".XETRA" — an unmapped ".DE" symbol 404s
# against this provider. (docs: https://eodhd.com/list-of-stock-markets)
_SUFFIX_REMAP = {"DE": "XETRA"}

DAILY_CALLS = 20
#: Of those, kept for the nightly price cross-check. Every other caller (the 15-minute price refresh of a series
#: pinned to ``eod``, the gap fill) shares the rest: they spent all 20 before 04:20 UTC (2026-12-26).
CROSS_CHECK_CALLS = 14
#: Answers already paid for today, by (UTC day, symbol, start, end). The refresh asks the same window every
#: 15 minutes, once per holder, and an end-of-day series does not change that often.
#: A failed or empty answer is kept too (it cost a call); only the price check asks such a window again.
_answered: dict[tuple[str, str, str | None, str | None], dict[str, Any]] = {}
_answered_lock = threading.Lock()


def _remember(key: tuple[str, str, str | None, str | None], result: dict[str, Any]) -> dict[str, Any]:
    with _answered_lock:
        for old in [k for k in _answered if k[0] != key[0]]:
            del _answered[old]
        _answered[key] = result
    return result


def _to_eodhd_symbol(symbol: str) -> str:
    if "." not in symbol:
        return symbol
    base, suffix = symbol.rsplit(".", 1)
    remapped = _SUFFIX_REMAP.get(suffix.upper())
    return f"{base}.{remapped}" if remapped else symbol


class EodProvider(MarketDataProvider):
    """EOD Historical Data provider for equity OHLCV and fundamentals."""

    name = "eod"
    capabilities = {"get_history", "get_fundamentals", "get_quote"}
    base_url = "https://eodhd.com/api"

    def __init__(self, api_key: str | None = None, *, enabled: bool = True):
        super().__init__(enabled=enabled)
        self.api_key = api_key
        self._enabled = enabled and api_key is not None
        # Free tier: 20 calls/day
    def _check_rate_limit(self, *, reserved: bool = False) -> str | None:
        """Check rate limits. Returns error message if throttled, None if allowed."""
        # EODHD's quota resets at midnight UTC, so the window is keyed by the day.
        # A rolling 24 h window refused the nightly check, which starts at the
        # same minute as the run before it.
        day = f"{datetime.now(UTC):%Y-%m-%d}"
        if not reserved:
            open_calls = DAILY_CALLS - CROSS_CHECK_CALLS
            shared = get_shared_limiter(
                f"eod-open/{day}",
                RateLimitConfig(max_calls=open_calls, window_seconds=86400, description="EODHD calls not reserved"),
            )
            if shared.acquire() is None:
                return f"EODHD daily limit: the {open_calls} calls not reserved for the price check are used."
        limiter = get_shared_limiter(
            f"eod/{day}",
            RateLimitConfig(max_calls=DAILY_CALLS, window_seconds=86400, description="EODHD free tier: 20/day"),
        )
        if limiter.acquire() is None:
            return "EODHD daily rate limit exceeded (20/day)."
        return None

    def _get(self, endpoint: str, symbol: str, params: dict[str, Any]) -> Any:
        """GET a JSON endpoint from EOD Historical Data, sanitizing HTTP errors.

        Never re-raise httpx's default error: its message embeds the full
        request URL including the api_token, which callers log and store in
        ``ProviderHealth.meta_json``.
        """
        eodhd_symbol = _to_eodhd_symbol(symbol)
        url = f"{self.base_url}/{endpoint}/{eodhd_symbol}"
        with httpx.Client(timeout=10.0) as client:
            resp = client.get(url, params=params)
            if resp.status_code >= 400:
                raise ValueError(f"EOD Historical Data HTTP {resp.status_code} for {endpoint}/{eodhd_symbol}")
            return resp.json()

    def status(self) -> dict[str, Any]:
        base = super().status()
        if not self.api_key:
            base["available"] = False
            base["message"] = "EOD Historical Data API key not configured."
        elif not self._enabled:
            base["available"] = False
            base["message"] = "EOD Historical Data provider is disabled."
        else:
            base["available"] = True
            base["message"] = "EOD Historical Data provider is configured."
        return base

    def get_history(
        self,
        symbol: str,
        start: str | None = None,
        end: str | None = None,
        days: int | None = None,
        reserved: bool = False,
    ) -> dict[str, Any]:
        """Fetch historical OHLCV from EOD Historical Data.

        Args:
            symbol: Ticker with exchange suffix (e.g., 'AAPL.US', 'SAP.DE').
            start: ISO format start date.
            end: ISO format end date.
            days: Number of days to fetch from today.
            reserved: The nightly price cross-check, which may use its reserved calls.
        """
        if not self._enabled:
            return self.unavailable("history", "EOD Historical Data API key not configured")
        today = f"{datetime.now(UTC):%Y-%m-%d}"
        key = (today, symbol, start, end)
        with _answered_lock:
            known = _answered.get(key)
        if known is not None and (known["ok"] or not reserved):
            return dict(known)
        rate_error = self._check_rate_limit(reserved=reserved)
        if rate_error:
            return self.unavailable("history", rate_error, reason="rate_limited")

        try:
            params = {"api_token": self.api_key, "fmt": "json"}
            if start:
                params["from"] = start
            if end:
                params["to"] = end

            data = self._get("eod", symbol, params)

            if not isinstance(data, list):
                return _remember(key, provider_result(
                    self.name,
                    ok=False,
                    error="Unexpected response format from EOD Historical Data",
                ))

            if len(data) == 0:
                return _remember(key, provider_result(self.name, ok=False, error=f"No data found for {symbol}"))

            # Transform to standard format. EODHD's `close` is the raw close;
            # `adjusted_close` folds in splits and dividends. Stored bars must
            # be total return (plan 2026-10-12, D1), so the close is the
            # adjusted one and open/high/low are scaled by the same factor —
            # the raw `close` is what made `eod` bars sit off the scale of the
            # yfinance bars of the same symbol.
            records = [_adjusted_record(row) for row in data if isinstance(row, dict)]

            return _remember(key, provider_result(
                self.name,
                ok=True,
                data=records,
                as_of=datetime.now(),
                confidence=0.98,
            ))

        except Exception as e:
            return _remember(key, provider_result(
                self.name,
                ok=False,
                error=str(e),
                warnings=[f"EOD Historical Data fetch failed: {str(e)}"],
            ))

    def get_fundamentals(self, symbol: str) -> dict[str, Any]:
        """Fetch fundamentals (company info + financials) from EOD Historical Data."""
        if not self._enabled:
            return self.unavailable(
                "fundamentals", "EOD Historical Data API key not configured"
            )
        rate_error = self._check_rate_limit()
        if rate_error:
            return self.unavailable("fundamentals", rate_error, reason="rate_limited")

        try:
            params = {"api_token": self.api_key}
            data = self._get("fundamentals", symbol, params)

            return provider_result(
                self.name,
                ok=True,
                data=data,
                as_of=datetime.now(),
                confidence=0.95,
            )

        except Exception as e:
            return provider_result(
                self.name,
                ok=False,
                error=str(e),
                warnings=[f"EOD fundamentals fetch failed: {str(e)}"],
            )

    def get_quote(self, symbol: str) -> dict[str, Any]:
        """Fetch real-time quote from EOD Historical Data."""
        if not self._enabled:
            return self.unavailable(
                "quote", "EOD Historical Data API key not configured"
            )
        rate_error = self._check_rate_limit()
        if rate_error:
            return self.unavailable("quote", rate_error, reason="rate_limited")

        try:
            params = {"api_token": self.api_key, "fmt": "json"}
            data = self._get("real-time", symbol, params)

            if "error" in data:
                return provider_result(
                    self.name,
                    ok=False,
                    error=data.get("error"),
                )

            return provider_result(
                self.name,
                ok=True,
                data={
                    "symbol": data.get("code"),
                    "price": data.get("close"),
                    "timestamp": data.get("timestamp"),
                },
                as_of=datetime.now(),
                confidence=0.99,
            )

        except Exception as e:
            return provider_result(
                self.name,
                ok=False,
                error=str(e),
                warnings=[f"EOD quote fetch failed: {str(e)}"],
            )


def _adjusted_record(row: dict[str, Any]) -> dict[str, Any]:
    """One EODHD bar with OHLC restated on the adjusted-close scale."""
    close = row.get("close")
    adjusted = row.get("adjusted_close")
    factor = 1.0
    try:
        if close and adjusted:
            factor = float(adjusted) / float(close)
    except (TypeError, ValueError, ZeroDivisionError):
        factor = 1.0

    def _scaled(value: Any) -> Any:
        try:
            return float(value) * factor if value is not None else None
        except (TypeError, ValueError):
            return None

    return {
        "date": row.get("date"),
        "open": _scaled(row.get("open")),
        "high": _scaled(row.get("high")),
        "low": _scaled(row.get("low")),
        "close": adjusted if adjusted is not None else close,
        "raw_close": close,
        "volume": row.get("volume"),
    }
