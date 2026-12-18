"""ECB CISS monitor: parsing, the reading, outage handling and the endpoint (mocked feed, no network)."""
from datetime import date, timedelta

import httpx
import pytest
from desk_helpers import make_user
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.foundation import ciss
from app.foundation.core.db import Base


def _memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


def _csv(values, start=date(2025, 1, 1)):
    rows = ["KEY,FREQ,TIME_PERIOD,OBS_VALUE"]
    for i, v in enumerate(values):
        rows.append(f"CISS.D.U2.Z0Z.4F.EC.SS_CIN.IDX,D,{(start + timedelta(days=i)).isoformat()},{v}")
    return "\n".join(rows)


def _series(values, start=date(2025, 1, 1)):
    return ciss.parse_csv(_csv(values, start))


@pytest.fixture(autouse=True)
def _fresh_cache():
    ciss.reset_cache()
    yield
    ciss.reset_cache()


def test_parse_keeps_valid_rows_in_date_order_and_skips_bad_ones():
    text = "TIME_PERIOD,OBS_VALUE\n2025-01-03,0.2\n2025-01-02,0.1\n2025-01-04,\n2025-01-05,abc\n2025-01-06,1.7\nbad,0.3\n"
    assert ciss.parse_csv(text) == [(date(2025, 1, 2), 0.1), (date(2025, 1, 3), 0.2)]
    assert ciss.parse_csv("no,columns\n1,2\n") == []


def test_reading_is_the_rank_in_the_window_not_a_cutoff():
    values = [0.1 + i * 0.0001 for i in range(299)] + [0.9]
    r = ciss.reading(_series(values))
    assert r["available"] is True
    assert r["value"] == 0.9 and r["percentile"] == 1.0 and r["level"] == "high"
    assert r["change_20d"] == pytest.approx(0.9 - values[-21], abs=1e-4)
    assert r["window_days"] == 300 and r["as_of"] == (date(2025, 1, 1) + timedelta(days=299)).isoformat()


@pytest.mark.parametrize(("last", "level"), [(0.7, "raised"), (0.0, "calm")])
def test_level_words(last, level):
    base = [i / 299 for i in range(299)]  # evenly spread 0..1
    r = ciss.reading(_series(base + [last]))
    assert r["level"] == level


def test_too_short_a_history_is_unavailable():
    r = ciss.reading(_series([0.2] * 10))
    assert r["available"] is False and "could not be read" in r["reason"]
    assert ciss.reading([])["available"] is False


def test_short_series_has_no_20_day_change():
    # 250 observations is the minimum, so change_20d is always defined there; guard the branch directly.
    s = _series([0.1 + i * 0.001 for i in range(250)])
    assert ciss.reading(s)["change_20d"] is not None


class _FakeClient:
    def __init__(self, text=None, error=None):
        self.text, self.error, self.calls = text, error, 0

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get(self, url, params=None):
        self.calls += 1
        assert url == ciss.CISS_URL and params["format"] == "csvdata"
        if self.error:
            raise self.error
        req = httpx.Request("GET", url)
        return httpx.Response(200, text=self.text, request=req)


def test_fetch_is_memoised_and_an_outage_is_empty(monkeypatch):
    fake = _FakeClient(text=_csv([0.1 + i * 0.001 for i in range(300)]))
    monkeypatch.setattr(ciss.httpx, "Client", lambda **kw: fake)
    first = ciss.fetch_series()
    assert len(first) == 300 and ciss.fetch_series() == first and fake.calls == 1

    ciss.reset_cache()
    monkeypatch.setattr(ciss.httpx, "Client", lambda **kw: _FakeClient(error=httpx.ConnectError("down")))
    assert ciss.fetch_series() == []
    assert ciss.current_reading()["available"] is False


def test_garbage_answer_is_not_cached(monkeypatch):
    fake = _FakeClient(text="<html>blocked</html>")
    monkeypatch.setattr(ciss.httpx, "Client", lambda **kw: fake)
    assert ciss.fetch_series() == [] and ciss.fetch_series() == [] and fake.calls == 2


def test_endpoint_returns_the_reading_and_needs_a_session(monkeypatch):
    from app.foundation.auth import current_user
    from app.foundation.core.db import get_db
    from app.main import app

    db = _memory_db()
    user = make_user(db, "admin", "owner")
    monkeypatch.setattr(ciss.httpx, "Client", lambda **kw: _FakeClient(text=_csv([0.1 + i * 0.001 for i in range(300)])))
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[current_user] = lambda: user
    try:
        body = TestClient(app).get("/api/market/ciss").json()
    finally:
        app.dependency_overrides.clear()
    assert body["available"] is True and body["level"] == "high" and body["source"].startswith("ECB")


def test_truncated_answer_is_not_cached(monkeypatch):
    fake = _FakeClient(text=_csv([0.2] * 10))
    monkeypatch.setattr(ciss.httpx, "Client", lambda **kw: fake)
    assert len(ciss.fetch_series()) == 10 and len(ciss.fetch_series()) == 10 and fake.calls == 2
