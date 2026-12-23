"""The two Redis calls, with the server faked (tests run without one)."""

import asyncio
import json

import redis.asyncio

from app.foundation.auth import ChallengeStore
from app.interface.api import health


class _Client:
    def __init__(self, stored: dict[str, str]) -> None:
        self.stored = stored

    def getdel(self, key: str) -> str | None:
        return self.stored.pop(key, None)


def test_challenge_is_read_once_from_redis(monkeypatch) -> None:
    client = _Client({"quantfolio:passkey:abc": json.dumps({"user": "u1"})})
    store = ChallengeStore()
    monkeypatch.setattr(store, "_redis", lambda: client)
    assert store.pop("abc") == {"user": "u1"}
    assert store.pop("abc") is None


def test_redis_health_check_pings(monkeypatch) -> None:
    calls: list[str] = []

    class _Async:
        async def ping(self) -> bool:
            calls.append("ping")
            return True

        async def close(self) -> None:
            calls.append("close")

    monkeypatch.setattr(health, "get_settings", lambda: type("S", (), {"redis_url": "redis://example"})())
    monkeypatch.setattr(redis.asyncio, "from_url", lambda url: _Async())
    assert asyncio.run(health.check_redis()) is True
    assert calls == ["ping", "close"]
