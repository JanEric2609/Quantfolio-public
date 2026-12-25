import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.foundation import auth, family
from app.foundation.core.db import get_db
from app.foundation.core.security import hash_password
from app.foundation.models.entities import User
from app.main import app
from conftest import _memory_db


@pytest.fixture()
def env():
    db = _memory_db()
    app.dependency_overrides[get_db] = lambda: db
    owner = User(username="owner", password_hash=hash_password("owner-password"), role="admin")
    db.add(owner)
    db.commit()
    yield db, owner
    app.dependency_overrides.clear()


def _client(db, user):
    c = TestClient(app)
    from app.foundation.core.security import create_token

    c.cookies.set(auth.COOKIE_NAME, create_token(user.id, {"username": user.username, "session_version": user.session_version or 0}))
    return c


def test_is_allowed_is_fail_closed():
    assert family.is_allowed("GET", "/api/portfolio/holdings")
    assert family.is_allowed("DELETE", "/api/portfolio/holdings/abc")
    assert not family.is_allowed("POST", "/api/portfolio/holdings/abc")
    assert not family.is_allowed("GET", "/api/settings")
    assert not family.is_allowed("GET", "/api/portfolio/accounts")
    assert not family.is_allowed("GET", "/api/market/providers/status")


def test_owner_creates_family_user_and_data_stays_separate(env):
    db, owner = env
    oc = _client(db, owner)
    r = oc.post("/api/family/users", json={"username": "mum", "password": "mum-password-1", "language": "de"})
    assert r.status_code == 200 and r.json()["language"] == "de"
    mum = db.query(User).filter_by(username="mum").one()
    assert mum.role == "family"
    mc = _client(db, mum)
    h = mc.post("/api/portfolio/holdings", json={"ticker": "IWDA.AS", "name": "MSCI World", "asset_type": "etf", "quantity": 3, "avg_buy_price": 80})
    assert h.status_code in (200, 201), h.text
    assert len(mc.get("/api/portfolio/holdings").json()) == 1
    assert oc.get("/api/portfolio/holdings").json() == []


def test_family_user_cannot_reach_owner_endpoints(env):
    db, owner = env
    user = family.create_family_user(db, "dad", "dad-password-1")
    c = _client(db, user)
    for method, path in [("get", "/api/settings"), ("get", "/api/family/users"), ("get", "/api/desk/status"), ("get", "/api/portfolio/accounts")]:
        assert getattr(c, method)(path).status_code in (403, 404), path
    assert c.get("/api/family/users").status_code == 403


def test_preferences_roundtrip_and_limits(env):
    db, owner = env
    user = family.create_family_user(db, "mum", "mum-password-1", "de")
    c = _client(db, user)
    p = c.get("/api/me").json()["preferences"]
    assert p["language"] == "de" and p["ui_mode"] == "simple" and not p["onboarded"]
    p = c.put("/api/me/preferences", json={"sections": ["watchlist", "bogus"], "onboarded": True}).json()
    assert p["sections"] == ["overview", "watchlist"] and p["onboarded"]
    assert c.put("/api/me/preferences", json={"ui_mode": "full"}).status_code == 403
    assert c.put("/api/me/preferences", json={"language": "fr"}).status_code == 422
    me = c.get("/api/me").json()
    assert me["role"] == "family"


def test_owner_defaults_unchanged(env):
    db, owner = env
    p = family.get_preferences(db, owner)
    assert p["ui_mode"] == "full" and p["onboarded"] and "learn" in p["sections"]
    oc = _client(db, owner)
    assert oc.put("/api/me/preferences", json={"language": "de"}).json()["language"] == "de"


def test_admin_manages_only_family_accounts(env):
    db, owner = env
    oc = _client(db, owner)
    u = family.create_family_user(db, "mum", "mum-password-1")
    assert oc.post(f"/api/family/users/{u.id}/password", json={"password": "new-password-2"}).status_code == 200
    assert oc.post(f"/api/family/users/{owner.id}/password", json={"password": "new-password-2"}).status_code == 404
    assert oc.delete(f"/api/family/users/{owner.id}").status_code == 404
    assert oc.delete(f"/api/family/users/{u.id}").status_code == 200
    assert [x["username"] for x in oc.get("/api/family/users").json()] == []
    with pytest.raises(Exception):
        family.create_family_user(db, "owner", "whatever-123")


def test_blank_username_is_rejected(env):
    db, owner = env
    oc = _client(db, owner)
    r = oc.post("/api/family/users", json={"username": "   ", "password": "long-password-1"})
    assert r.status_code == 422


def test_invite_link_creates_own_account_once(env):
    db, owner = env
    oc = _client(db, owner)
    r = oc.post("/api/family/invites", json={"language": "de", "label": "Mum"})
    assert r.status_code == 200
    token = r.json()["token"]
    assert len(oc.get("/api/family/invites").json()) == 1
    anon = TestClient(app)
    assert anon.post("/api/auth/invite/check", json={"token": token}).json() == {"valid": True, "language": "de"}
    ok = anon.post("/api/auth/invite/accept", json={"token": token, "username": "mum", "password": "mum-password-1"})
    assert ok.status_code == 200
    mum = db.query(User).filter_by(username="mum").one()
    assert mum.role == "family"
    assert family.get_preferences(db, mum)["language"] == "de"
    # single use (fresh client: the first one now holds mum's session cookie)
    anon = TestClient(app)
    assert anon.post("/api/auth/invite/check", json={"token": token}).status_code == 404
    again = anon.post("/api/auth/invite/accept", json={"token": token, "username": "x2", "password": "mum-password-1"})
    assert again.status_code == 404
    assert oc.get("/api/family/invites").json() == []


def test_invite_taken_username_keeps_invite_usable(env):
    db, owner = env
    token = _client(db, owner).post("/api/family/invites", json={}).json()["token"]
    anon = TestClient(app)
    bad = anon.post("/api/auth/invite/accept", json={"token": token, "username": "owner", "password": "some-password-1"})
    assert bad.status_code == 409
    good = anon.post("/api/auth/invite/accept", json={"token": token, "username": "dad", "password": "some-password-1"})
    assert good.status_code == 200


def test_invite_requires_admin_and_unknown_token_is_404(env):
    db, owner = env
    user = family.create_family_user(db, "dad", "dad-password-1")
    assert _client(db, user).post("/api/family/invites", json={}).status_code == 403
    assert TestClient(app).post("/api/family/invites", json={}).status_code in (401, 403)
    assert TestClient(app).post("/api/auth/invite/check", json={"token": "nope-nope-nope"}).status_code == 404


def test_expired_and_revoked_invites_fail(env):
    from datetime import datetime, timedelta, timezone

    from app.foundation.models.entities import Invite

    db, owner = env
    oc = _client(db, owner)
    a = oc.post("/api/family/invites", json={}).json()
    b = oc.post("/api/family/invites", json={}).json()
    db.query(Invite).filter_by(id=a["id"]).one().expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db.commit()
    anon = TestClient(app)
    assert anon.post("/api/auth/invite/check", json={"token": a["token"]}).status_code == 404
    assert oc.delete(f"/api/family/invites/{b['id']}").status_code == 200
    assert anon.post("/api/auth/invite/check", json={"token": b["token"]}).status_code == 404
    assert oc.delete(f"/api/family/invites/{b['id']}").status_code == 404


def test_invite_is_given_back_when_account_creation_hits_a_race(env, monkeypatch):
    from sqlalchemy.exc import IntegrityError

    db, owner = env
    token = _client(db, owner).post("/api/family/invites", json={}).json()["token"]

    def boom(*args, **kwargs):
        raise IntegrityError("insert", {}, Exception("unique"))

    monkeypatch.setattr(family, "create_family_user", boom)
    anon = TestClient(app)
    assert anon.post("/api/auth/invite/accept", json={"token": token, "username": "dad", "password": "some-password-1"}).status_code == 409
    monkeypatch.undo()
    assert TestClient(app).post("/api/auth/invite/check", json={"token": token}).status_code == 200


def test_family_may_manage_only_passkey_routes_for_itself():
    assert family.is_allowed("POST", "/api/auth/passkey/register/options")
    assert family.is_allowed("POST", "/api/auth/passkey/register/verify")
    assert family.is_allowed("GET", "/api/auth/passkey/credentials")
    assert family.is_allowed("DELETE", "/api/auth/passkey/credentials/abc")
    assert not family.is_allowed("POST", "/api/auth/password-reset/request")


def test_knowledge_level_defaults_saves_and_rejects_unknown(env):
    db, owner = env
    assert family.get_preferences(db, owner)["knowledge_level"] == "expert"
    mum = family.create_family_user(db, "mum", "mum-password-1")
    assert family.get_preferences(db, mum)["knowledge_level"] == "beginner"
    c = _client(db, mum)
    r = c.put("/api/me/preferences", json={"knowledge_level": "informed"})
    assert r.status_code == 200 and r.json()["knowledge_level"] == "informed"
    assert c.get("/api/me").json()["preferences"]["knowledge_level"] == "informed"
    assert c.put("/api/me/preferences", json={"knowledge_level": "guru"}).status_code == 422


def test_family_risk_views_read_only_the_callers_own_book(env):
    db, owner = env
    assert family.is_allowed("GET", "/api/portfolio/xray")
    assert family.is_allowed("GET", "/api/portfolio/stress")
    assert not family.is_allowed("POST", "/api/portfolio/stress")
    mum = family.create_family_user(db, "mum", "mum-password-1")
    mc = _client(db, mum)
    r = mc.post("/api/portfolio/holdings", json={"ticker": "IWDA.AS", "name": "MSCI World", "asset_type": "etf", "quantity": 3, "avg_buy_price": 80})
    assert r.status_code in (200, 201), r.text
    assert mc.get("/api/portfolio/xray").status_code == 200
    stress = mc.get("/api/portfolio/stress")
    assert stress.status_code == 200
    assert stress.json().get("estimate") is True and stress.json().get("not_tax_advice") is True
    # The owner holds nothing of their own here, so their X-ray stays empty.
    assert _client(db, owner).get("/api/portfolio/xray").json()["available"] is False
    assert "risk" in family.SECTIONS and "risk" in family.DEFAULT_SECTIONS


def test_instrument_search_finds_by_name_symbol_and_isin_for_members(env):
    from app.foundation.models.entities import Asset

    db, owner = env
    db.add_all([
        Asset(isin="IE00B4L5Y983", symbol="IWDA.AS", exchange="AMS", name="iShares Core MSCI World UCITS ETF", asset_type="etf", currency="EUR"),
        Asset(isin="IE00B4L5Y983", symbol="EUNL.DE", exchange="XETRA", name="iShares Core MSCI World UCITS ETF", asset_type="etf", currency="EUR"),
        Asset(isin="US0378331005", symbol="AAPL", exchange="NASDAQ", name="Apple Inc.", asset_type="stock", currency="USD"),
    ])
    db.commit()
    assert family.is_allowed("GET", "/api/portfolio/instrument-search")
    assert not family.is_allowed("POST", "/api/portfolio/instrument-search")
    mum = family.create_family_user(db, "mum", "mum-password-1")
    c = _client(db, mum)
    by_name = c.get("/api/portfolio/instrument-search", params={"q": "msci world"}).json()
    assert len(by_name) == 1 and by_name[0]["isin"] == "IE00B4L5Y983"  # one row per ISIN
    assert c.get("/api/portfolio/instrument-search", params={"q": "aapl"}).json()[0]["name"] == "Apple Inc."
    assert c.get("/api/portfolio/instrument-search", params={"q": "US0378"}).json()[0]["ticker"] == "AAPL"
    assert c.get("/api/portfolio/instrument-search", params={"q": "zzzz"}).json() == []
    assert c.get("/api/portfolio/instrument-search", params={"q": "a"}).status_code == 422


def test_instrument_search_ignores_a_blank_query(env):
    db, owner = env
    mum = family.create_family_user(db, "mum", "mum-password-1")
    assert _client(db, mum).get("/api/portfolio/instrument-search", params={"q": "   "}).json() == []


def test_family_target_mix_is_the_callers_own_and_the_drift_view_stays_closed(env):
    db, owner = env
    mum = family.create_family_user(db, "mum2", "mum-password-1")
    mc, oc = _client(db, mum), _client(db, owner)
    mix = [
        {"asset_type": "equities", "target_pct": 70, "tolerance_pct": 5},
        {"asset_type": "bonds", "target_pct": 20, "tolerance_pct": 5},
        {"asset_type": "cash", "target_pct": 10, "tolerance_pct": 5},
    ]
    assert mc.put("/api/portfolio/target-allocation", json=mix).status_code == 200
    assert {a["asset_type"]: a["target_pct"] for a in mc.get("/api/portfolio/target-allocation").json()["allocations"]} == {
        "equities": 70, "bonds": 20, "cash": 10,
    }
    assert oc.get("/api/portfolio/target-allocation").json()["allocations"] == []
    bad = [{"asset_type": "equities", "target_pct": 50, "tolerance_pct": 5}]
    assert mc.put("/api/portfolio/target-allocation", json=bad).status_code == 400
    # The drift view also reads the owner's plan sleeves: stays closed to members.
    assert mc.get("/api/portfolio/target-allocation/drift").status_code == 403
    assert "goal" in family.SECTIONS and "goal" not in family.DEFAULT_SECTIONS


def test_brokers_choice_is_saved_cleaned_and_per_user(env):
    db, owner = env
    mum = family.create_family_user(db, "mum3", "mum-password-1")
    mc, oc = _client(db, mum), _client(db, owner)
    assert mc.get("/api/me").json()["preferences"]["brokers"] == []
    r = mc.put("/api/me/preferences", json={"brokers": ["dkb", "nonsense", "dkb"]})
    assert r.status_code == 200 and r.json()["brokers"] == ["dkb"]
    assert mc.get("/api/me").json()["preferences"]["brokers"] == ["dkb"]
    assert oc.get("/api/me").json()["preferences"]["brokers"] == []
    assert mc.put("/api/me/preferences", json={"brokers": []}).json()["brokers"] == []


def test_holdings_carry_the_funds_ter(env):
    from decimal import Decimal

    from app.foundation.models.entities import Asset, Security

    db, owner = env
    db.add(Security(isin="IE00B4L5Y983", canonical_name="iShares Core MSCI World", ter=Decimal("0.20")))
    db.add(Asset(isin="IE00B5BMR087", symbol="CSPX", name="iShares Core S&P 500", exchange="XETRA", currency="EUR", asset_type="etf", ter=Decimal("0.07")))
    db.commit()
    c = _client(db, owner)
    for ticker, isin in (("EUNL.DE", "IE00B4L5Y983"), ("SXR8.DE", "IE00B5BMR087"), ("AAPL", "US0378331005")):
        r = c.post("/api/portfolio/holdings", json={"ticker": ticker, "isin": isin, "name": ticker, "asset_type": "etf", "quantity": 1, "avg_buy_price": 10})
        assert r.status_code in (200, 201), r.text
    ter = {h["ticker"]: h["ter_pct"] for h in c.get("/api/portfolio/holdings").json()}
    assert ter == {"EUNL.DE": 0.2, "SXR8.DE": 0.07, "AAPL": None}


def test_language_counts_as_chosen_only_once_chosen(env):
    db, owner = env
    oc = _client(db, owner)
    assert oc.get("/api/me").json()["preferences"]["language_set"] is False
    # Saving something else must not fix the screen to English.
    other = oc.put("/api/me/preferences", json={"knowledge_level": "informed"}).json()
    assert other["language_set"] is False and other["language"] == "en"
    chosen = oc.put("/api/me/preferences", json={"language": "de"}).json()
    assert chosen["language_set"] is True and chosen["language"] == "de"
    invited = family.create_family_user(db, "mum", "mum-password-1", "de")
    assert family.get_preferences(db, invited)["language_set"] is True


def test_a_name_that_differs_only_in_capitals_is_taken(env):
    db, _ = env
    family.create_family_user(db, "Mama", "mama-password-1")
    with pytest.raises(HTTPException) as taken:
        family.create_family_user(db, "mama", "mama-password-2")
    assert taken.value.status_code == 409


def test_a_crash_in_the_family_pages_reaches_the_owners_error_list(env):
    db, _ = env
    mum = family.create_family_user(db, "mum", "mum-password-1")
    r = _client(db, mum).post("/api/errors/client", json={"message": "x is undefined", "location": "/family"})
    assert r.status_code == 200 and r.json() == {"recorded": True}
    assert not family.is_allowed("GET", "/api/errors")


def test_family_analysis_is_own_book_only_and_takes_nothing_from_the_owners_plan(env):
    from app.foundation.settings import upsert_public_settings

    db, owner = env
    upsert_public_settings(db, {"monthly_contribution_eur": 4321, "mc_goal_eur": 987654, "allocator_universe_isins": "DE0005933931"})
    member = family.create_family_user(db, "mama", "long-enough-pw")
    client = _client(db, member)
    for path in ("risk", "projection", "optimization"):
        assert client.get(f"/api/quant/portfolio/{path}").status_code == 200, path
    assert client.get("/api/quant/correlation-matrix").status_code == 200
    body = client.get("/api/quant/portfolio/projection?years=60&paths=50000").json()
    assert body["inputs"]["monthly_contribution_eur"] == 0
    assert body["inputs"]["goal_eur"] is None
    assert (body["inputs"]["years"], body["inputs"]["paths"]) == (40, 5000)
    allocator = client.get("/api/quant/portfolio/allocator").json()
    assert allocator.get("universe_is_default") is True
    assert client.get("/api/quant/portfolio/real/rebalance").status_code == 403


def test_quant_lab_tools_are_open_but_the_owners_controls_are_not():
    for method, path in (
        ("GET", "/api/quant/portfolio/allocator"),
        ("GET", "/api/quant/portfolio/projection/long-history"),
        ("GET", "/api/quant/goals"),
        ("GET", "/api/quant/backtest/strategies"),
        ("POST", "/api/quant/backtest/run"),
        ("GET", "/api/quant/regime/factor-weights"),
        ("GET", "/api/data/regime/history"),
        ("GET", "/api/market/ciss"),
    ):
        assert family.is_allowed(method, path), path
    for method, path in (
        ("PUT", "/api/settings"),
        ("GET", "/api/settings"),
        ("GET", "/api/quant/portfolio/real/rebalance"),
        ("POST", "/api/data/backfill/holdings/async"),
        ("GET", "/api/quant/research/llm-analyze"),
        ("POST", "/api/quant/research/sync"),
        ("GET", "/api/alphacrafter/dossiers"),
    ):
        assert not family.is_allowed(method, path), path


def test_member_backtests_are_counted_apart_and_read_in_german(env, monkeypatch):
    from datetime import date, timedelta

    from app.foundation import eur_prices
    from app.foundation.models.entities import TrialLedgerEntry

    db, owner = env
    member = family.create_family_user(db, "papa", "long-enough-pw", "de")
    days = [date(2016, 1, 4) + timedelta(days=i) for i in range(3600)]
    closes = {d.isoformat(): 100.0 + (i % 40) + i * 0.02 for i, d in enumerate(d for d in days if d.weekday() < 5)}
    monkeypatch.setattr(eur_prices, "eur_closes", lambda *a, **k: closes)
    body = {"ticker": "IWDA.AS", "strategy": "trend", "years": 5}
    r = _client(db, member).post("/api/quant/backtest/run", json=body)
    assert r.status_code == 200 and r.json()["available"], r.text
    assert any(word in r.json()["evidence"]["why"] for word in ("Belege", "nicht", "Regel", "Jahr"))
    assert {t.context for t in db.query(TrialLedgerEntry).all()} == {f"backtest_member:{member.id}"}
    assert _client(db, owner).post("/api/quant/backtest/run", json=body).status_code == 200
    assert db.query(TrialLedgerEntry).filter(TrialLedgerEntry.context == "backtest").count() == 1


def test_quant_lab_book_views_show_only_the_callers_data(env):
    db, owner = env
    member = family.create_family_user(db, "mama", "long-enough-pw")
    mine, theirs = _client(db, member), _client(db, owner)
    body = {"name": "owner idea", "universe": ["EUNL.DE"], "strategy_type": "momentum"}
    made = theirs.post("/api/quant/experiments", json=body)
    assert made.status_code == 200, made.text
    assert mine.get("/api/quant/experiments").json() == []
    assert mine.post(f"/api/quant/experiments/{made.json()['id']}/run").status_code == 404
    assert mine.get(f"/api/quant/experiments/{made.json()['id']}/runs").status_code == 404
    for path in (
        "portfolio/summary", "portfolio/real/holdings", "portfolio/real/performance", "portfolio/real/summary",
        "portfolio/real/risk", "factors/attribution", "factors/dashboard", "factors/rotation", "runs/recent", "graveyard",
    ):
        assert mine.get(f"/api/quant/{path}").status_code == 200, path
    assert mine.get("/api/attribution/runs").status_code == 200
    for path in ("factors/pooled-ml", "research/summary", "research/llm-propose", "goals/rebalance"):
        assert mine.get(f"/api/quant/{path}").status_code == 403, path
    assert mine.post("/api/data/backfill/holdings/async").status_code == 403


def test_spending_pages_show_and_change_only_the_callers_rows(env):
    db, owner = env
    member = family.create_family_user(db, "mama", "long-enough-pw")
    mine, theirs = _client(db, member), _client(db, owner)
    cat = theirs.post("/api/budget/categories", json={"name": "Owner only", "color": "#000000", "icon": "home", "type": "expense"}).json()
    expense = {"date": "2026-12-01", "amount": "-12.50", "description": "owner coffee", "category_id": cat["id"]}
    spent = theirs.post("/api/budget/expenses", json=expense).json()
    sub = theirs.post("/api/budget/subscriptions", json={"name": "owner gym", "amount": "20", "billing_cycle": "monthly", "next_due_date": "2026-12-28"}).json()
    bill = theirs.post("/api/budget/invoices", json={"issuer": "owner bill", "amount": "80", "due_date": "2026-12-30"}).json()
    pay = theirs.post("/api/budget/income-sources", json={"name": "owner salary", "amount": "3000", "frequency": "monthly", "next_date": "2026-12-28"}).json()
    rule = theirs.post("/api/budget/rules", json={"pattern": "OWNERSHOP", "category_id": cat["id"]}).json()

    for path in ("expenses", "subscriptions", "invoices", "income-sources", "subscriptions/suggestions"):
        r = mine.get(f"/api/budget/{path}")
        assert r.status_code == 200 and r.json() == [], (path, r.text)
    assert "Owner only" not in mine.get("/api/budget/categories").text
    assert "OWNERSHOP" not in mine.get("/api/budget/rules").text
    for path in ("summary?year=2026&month=12", "envelopes?year=2026&month=12", "envelopes/history", "buffer",
                 "reports/sankey?year=2026", "review?year=2026&month=12"):
        r = mine.get(f"/api/budget/{path}")
        assert r.status_code == 200, (path, r.text)
        assert "owner" not in r.text.lower(), path
    assert mine.get("/api/budget/summary?year=2026&month=12").json()["spent"] == 0

    for method, path, body in (
        ("put", f"expenses/{spent['id']}", {**expense, "category_id": None}),
        ("delete", f"expenses/{spent['id']}", None),
        ("delete", f"subscriptions/{sub['id']}", None),
        ("post", f"subscriptions/{sub['id']}/mark-paid", {}),
        ("delete", f"invoices/{bill['id']}", None),
        ("post", f"invoices/{bill['id']}/mark-paid", {}),
        ("delete", f"income-sources/{pay['id']}", None),
        ("delete", f"rules/{rule['id']}", None),
        ("delete", f"categories/{cat['id']}", None),
        ("put", f"envelopes/{cat['id']}", {"year": 2026, "month": 12, "budgeted_amount": "5"}),
        # Naming the owner's category in a row of one's own is refused too.
        ("post", "expenses", expense),
        ("post", "rules", {"pattern": "X", "category_id": cat["id"]}),
    ):
        kwargs = {} if body is None else {"json": body}
        r = getattr(mine, method)(f"/api/budget/{path}", **kwargs)
        assert r.status_code == 404, (method, path, r.status_code, r.text)
    assert len(theirs.get("/api/budget/expenses").json()) == 1
    assert "spending" in family.SECTIONS and "spending" in family.DEFAULT_SECTIONS


def test_performance_is_built_from_the_callers_own_snapshots(env):
    from datetime import date, timedelta
    from decimal import Decimal

    from app.foundation.models.entities import BookPositionSnapshot

    db, owner = env
    member = family.create_family_user(db, "mama", "long-enough-pw")
    for back in (3, 2, 1):
        db.add(BookPositionSnapshot(
            user_id=owner.id, snapshot_date=date.today() - timedelta(days=back), source="dkb",
            account_id="owner-depot", isin="IE00B4L5Y983", ticker="EUNL.DE", quantity=Decimal("10"),
            name="owner fund", current_price=Decimal("100"), current_value=Decimal("1000"),
        ))
    db.commit()
    body = _client(db, member).get("/api/quant/portfolio/real/performance").json()
    assert body["available"] is False and "owner-depot" not in str(body)
    assert "performance" in family.SECTIONS and "performance" in family.DEFAULT_SECTIONS


def test_activity_lists_only_the_callers_bookings(env):
    from datetime import date
    from decimal import Decimal

    from app.foundation.models.entities import ActivityLedgerEntry

    db, owner = env
    member = family.create_family_user(db, "tante", "long-enough-pw")
    for user, text in ((owner, "owner salary"), (member, "member rent")):
        db.add(ActivityLedgerEntry(
            user_id=user.id, source="dkb", activity_type="cashflow", date=date.today(),
            amount=Decimal("-10"), currency="EUR", description=text, dedupe_hash=text,
        ))
    db.commit()
    r = _client(db, member).get("/api/portfolio/activity")
    assert r.status_code == 200
    assert [row["description"] for row in r.json()] == ["member rent"]


def test_tax_estimate_uses_only_the_callers_data_and_choices(env):
    from app.foundation.settings import upsert_public_settings

    db, owner = env
    member = family.create_family_user(db, "onkel", "long-enough-pw")
    # The owner's allowance and church tax must not leak into a member's estimate.
    upsert_public_settings(db, {"freistellungsauftrag_amount": 37, "church_tax": "9", "tax_spouse_allowance": True})
    c = _client(db, member)
    body = c.get("/api/me/tax-estimate").json()
    assert body["allowance_eur"] == 1000 and body["tax_eur"] == 0 and body["funds"] == []
    assert body["estimate"] is True and body["not_tax_advice"] is True
    assert c.get("/api/me/tax-estimate?couple=true&church=9").json()["allowance_eur"] == 2000
    assert c.get("/api/tax/overview?year=2026").status_code == 403
    assert c.get("/api/tax/settings").status_code == 403


def test_news_and_ideas_give_away_nothing_of_the_owner(env):
    from datetime import UTC, datetime

    from app.foundation.models.entities import DiscoverCandidate, DiscoverRun, Holding, NewsItem, Portfolio

    db, owner = env
    member = family.create_family_user(db, "oma", "long-enough-pw")
    mine = Portfolio(user_id=member.id, name="P")
    db.add(mine)
    db.flush()
    db.add(Holding(portfolio_id=mine.id, ticker="MINE", name="Mine", quantity=1, asset_type="stock"))
    now = datetime.now(UTC)
    for i, (ticker, url) in enumerate([("MINE", "https://a.example/1"), ("OWNERS", "https://a.example/2"), (None, "http://a.example/3")]):
        db.add(NewsItem(title=f"news {ticker}", url=url, source="rss", ticker=ticker, published_at=now))
    db.add(NewsItem(title="from the owner's feed", url="https://a.example/4", source="rss", feed_ticker="OWNERS", published_at=now))
    run = DiscoverRun(user_id=owner.id, status="completed", params_json='{"focus": "owner secret"}', completed_at=now)
    db.add(run)
    db.flush()
    db.add(DiscoverCandidate(run_id=run.id, symbol="PICK", name="Pick AG", source="s", status="shortlisted", scores_json='{"x": 1}'))
    db.add(DiscoverCandidate(run_id=run.id, symbol="NOPE", source="s", status="rejected"))
    db.commit()
    c = _client(db, member)
    news = c.get("/api/me/news").json()
    assert {n["ticker"] for n in news} == {"MINE", None}
    assert [n["url"] for n in news if n["ticker"] is None] == [None]
    assert c.get("/api/me/ideas").json()["items"] == [{"symbol": "PICK", "name": "Pick AG"}]
    assert c.get("/api/news").status_code == 403
    assert c.get("/api/discover/runs").status_code == 403
