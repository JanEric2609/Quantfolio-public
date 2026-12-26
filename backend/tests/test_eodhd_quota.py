"""EODHD's 20 daily calls are kept for the jobs that ask for it by name."""
from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import patch

import pytest

from app.foundation.providers import eod_provider
from app.foundation.providers.base import MarketDataProvider, provider_result
from app.foundation.providers.registry import ProviderRegistry


class _Stub(MarketDataProvider):
    capabilities = {"get_quote", "get_history"}

    def __init__(self, name: str, ok: bool):
        super().__init__(enabled=True)
        self.name = name
        self.ok = ok
        self.calls = 0

    def get_quote(self, symbol):
        self.calls += 1
        return provider_result(self.name, ok=self.ok, data={"close": 1.0} if self.ok else None)

    def get_history(self, symbol, start=None, end=None, days=None):
        self.calls += 1
        return provider_result(self.name, ok=self.ok, data=[] if self.ok else None)


@pytest.fixture(autouse=True)
def _fresh_cache():
    eod_provider._answered.clear()


def test_eodhd_is_never_an_automatic_fallback():
    failing, eod = _Stub("yfinance", ok=False), _Stub("eod", ok=True)
    registry = ProviderRegistry([failing, eod])
    assert not registry.get_quote("SAP.DE")["ok"]
    assert not registry.get_history("SAP.DE")["ok"]
    assert eod.calls == 0
    assert registry.get_price_history("SAP.DE", provider="eod")["ok"]
    assert eod.calls == 1


def test_the_limit_starts_again_at_utc_midnight():
    class _Clock(datetime):
        day = 1

        @classmethod
        def now(cls, tz=None):
            return datetime(2031, 3, cls.day, 4, 20, tzinfo=UTC)

    provider = eod_provider.EodProvider("k")
    with patch.object(eod_provider, "datetime", _Clock):
        assert all(provider._check_rate_limit(reserved=True) is None for _ in range(20))
        assert provider._check_rate_limit() is not None
        _Clock.day = 2
        assert provider._check_rate_limit() is None


def test_other_callers_cannot_spend_the_price_checks_calls():
    class _Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2031, 4, 1, 0, 4, tzinfo=UTC)

    row = {"date": "2031-03-31", "open": 1, "high": 1, "low": 1, "close": 1, "adjusted_close": 1, "volume": 1}
    registry = ProviderRegistry([eod_provider.EodProvider("k")])
    with patch.object(eod_provider, "datetime", _Clock), \
            patch.object(eod_provider.EodProvider, "_get", return_value=[row]) as get:
        # The same window again, as the 15-minute refresh asks it: one call.
        for _ in range(30):
            assert registry.get_price_history("SAP.DE", start="2031-03-30", provider="eod")["ok"]
        assert get.call_count == 1
        # Other windows share what the check does not reserve.
        answers = [registry.get_price_history(f"S{i}.PA", provider="eod")["ok"] for i in range(10)]
        assert sum(answers) == eod_provider.DAILY_CALLS - eod_provider.CROSS_CHECK_CALLS - 1
        checks = [
            registry.get_price_history(f"C{i}.PA", provider="eod", reserved=True)["ok"]
            for i in range(eod_provider.CROSS_CHECK_CALLS)
        ]
        assert all(checks)
        assert not registry.get_price_history("Z.PA", provider="eod", reserved=True)["ok"]


def test_a_window_with_no_data_is_asked_again_only_by_the_price_check():
    registry = ProviderRegistry([eod_provider.EodProvider("k")])
    with patch.object(eod_provider.EodProvider, "_get", return_value=[]) as get:
        for _ in range(5):
            assert not registry.get_price_history("NONE.PA", start="2031-05-01", provider="eod")["ok"]
        assert get.call_count == 1
        assert not registry.get_price_history("NONE.PA", start="2031-05-01", provider="eod", reserved=True)["ok"]
        assert get.call_count == 2
