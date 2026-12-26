"""The retirement check behind the family overview."""
from __future__ import annotations

from app.foundation import auth, family, retirement
from app.foundation.core.db import get_db
from app.main import app
from conftest import _memory_db
from fastapi.testclient import TestClient


def _sim(**over):
    args = dict(age=60, retire_age=65, start=200_000, monthly_saving=500, monthly_need=1_000, shares=0.5, bonds=0.0)
    return retirement.simulate(**(args | over))


def test_drawing_less_lasts_longer_and_the_safe_amount_holds_up():
    small, big = _sim(monthly_need=500), _sim(monthly_need=2_500)
    assert small["lasting"] > big["lasting"]
    assert small["estimate"] is True and small["not_tax_advice"] is True
    safe = _sim()["safe_monthly"]
    assert _sim(monthly_need=safe)["lasting"] >= retirement.SAFE_SHARE
    assert _sim(monthly_need=safe + 100)["lasting"] < retirement.SAFE_SHARE


def test_cash_without_growth_runs_out_when_the_arithmetic_says():
    result = _sim(age=65, retire_age=65, start=120_000, monthly_saving=0, monthly_need=1_000, shares=0.0)
    # 120 months of 1,000 from 65: gone at about 75, far short of 95.
    assert result["lasting"] == 0 and result["median_out_age"] in (74, 75)


def test_a_member_saves_their_own_inputs_and_gets_an_answer():
    db = _memory_db()
    app.dependency_overrides[get_db] = lambda: db
    try:
        user = family.create_family_user(db, "papa", "long-enough-pw")
        client = TestClient(app)
        from app.foundation.core.security import create_token

        client.cookies.set(auth.COOKIE_NAME, create_token(user.id, {"username": user.username, "session_version": 0}))
        first = client.get("/api/me/retirement").json()
        assert first["inputs"] is None and first["result"] is None
        body = {"age": 58, "retire_age": 66, "monthly_need": 900, "monthly_saving": 200, "savings": 80_000}
        saved = client.put("/api/me/retirement", json=body)
        assert saved.status_code == 200, saved.text
        assert saved.json()["result"]["assumptions"]["start"] == 80_000
        assert client.get("/api/me/retirement").json()["inputs"] == body
        assert client.put("/api/me/retirement", json={**body, "age": 5}).status_code == 422
    finally:
        app.dependency_overrides.clear()


def test_the_safe_amount_is_not_capped_close_to_the_target_age():
    got = retirement.simulate(age=93, retire_age=93, start=480_000, monthly_saving=0, monthly_need=100,
                              shares=0.0, bonds=0.0)
    assert got["safe_monthly"] >= 19_000  # 480,000 in cash over 24 months
