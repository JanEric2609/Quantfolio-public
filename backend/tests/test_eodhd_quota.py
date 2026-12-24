"""EODHD's 20 daily calls are kept for the jobs that ask for it by name."""
from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import patch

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
        assert all(provider._check_rate_limit() is None for _ in range(20))
        assert provider._check_rate_limit() is not None
        _Clock.day = 2
        assert provider._check_rate_limit() is None
