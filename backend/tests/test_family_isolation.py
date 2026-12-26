"""Family accounts see and change only their own data, and never show up in the owner's.

One test per direction over every endpoint a member can reach. ``READS`` and
``WRITES`` must name exactly the operations on ``FAMILY_ALLOWED``: a new member
endpoint fails ``test_every_member_operation_has_an_isolation_case`` until it
gets a case here.
"""
import io
import json
import re
import zipfile
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi import HTTPException, Request
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.foundation import auth, control_center, family, quant_metrics
from app.foundation.core.db import get_db
from app.foundation.core.security import create_token, hash_password, limiter
from app.foundation.models import entities as m
from app.foundation.portfolio_service import _wealth_cache
from app.foundation.settings import upsert_public_settings
from app.main import app
from conftest import _memory_db

TODAY = date.today()
SHARED_ISIN = "IE00B4L5Y983"
#: (tag, own ticker, own ISIN, size factor). The size keeps one person's sums recognisable.
PEOPLE = {
    "owner": ("ownerx", "OWNT.DE", "DE0007164600", 1000),
    "me": ("minex", "MINE.DE", "DE0007236101", 1),
    "other": ("otherx", "OTHR.DE", "DE0008404005", 100),
}
TICKERS = ("EUNL.DE", "OWNT.DE", "MINE.DE", "OTHR.DE")
PERIOD = {"portfolio_id": "main", "benchmark_ticker": "EUNL.DE",
          "date_from": (TODAY - timedelta(days=200)).isoformat(), "date_to": TODAY.isoformat()}

#: Route template -> the URLs to read. ``{mine:x}`` is replaced by the caller's own row id.
READS: dict[str, list[str]] = {
    path: [path] for path in (
        "/api/me", "/api/me/retirement", "/api/me/tax-estimate", "/api/me/news", "/api/me/ideas", "/api/me/export",
        "/api/me/dkb", "/api/auth/status", "/api/auth/me", "/api/auth/sessions", "/api/auth/passkey/credentials",
        "/api/portfolio/holdings", "/api/portfolio/wealth", "/api/portfolio/xray",
        "/api/portfolio/stress", "/api/portfolio/stress/replay", "/api/portfolio/stress/tail",
        "/api/portfolio/stress/factors", "/api/portfolio/dividends", "/api/portfolio/snapshots",
        "/api/portfolio/activity", "/api/portfolio/watchlist", "/api/portfolio/target-allocation",
        "/api/budget/expenses", "/api/budget/summary", "/api/budget/subscriptions",
        "/api/budget/subscriptions/suggestions", "/api/budget/income-sources", "/api/budget/invoices",
        "/api/budget/categories", "/api/budget/rules", "/api/budget/envelopes", "/api/budget/envelopes/history",
        "/api/budget/buffer", "/api/budget/reports/sankey", "/api/budget/review", "/api/market/ciss",
        "/api/data/regime/history", "/api/quant/backtest/strategies", "/api/quant/experiments",
        "/api/quant/runs/recent", "/api/quant/graveyard", "/api/quant/factors/attribution",
        "/api/quant/factors/dashboard", "/api/quant/factors/rotation", "/api/quant/factors/smart-beta",
        "/api/quant/goals", "/api/quant/market/macro", "/api/quant/portfolio/summary", "/api/quant/portfolio/risk",
        "/api/quant/portfolio/optimization", "/api/quant/portfolio/allocator",
        "/api/quant/portfolio/real/holdings", "/api/quant/portfolio/real/performance",
        "/api/quant/portfolio/real/summary", "/api/quant/portfolio/real/risk", "/api/quant/portfolio/projection",
        "/api/quant/portfolio/projection/long-history", "/api/quant/regime/factor-weights",
        "/api/quant/correlation-matrix", "/api/attribution/runs",
    )
} | {
    "/api/me/dkb/sync/status": [],  # needs a session id: covered in WRITES below
    "/api/portfolio/instrument-search": ["/api/portfolio/instrument-search?q=fund"],
    "/api/market/quote/{ticker}": ["/api/market/quote/EUNL.DE"],
    "/api/market/history/{ticker}": ["/api/market/history/EUNL.DE"],
    "/api/quant/market/sentiment/{ticker}": ["/api/quant/market/sentiment/EUNL.DE"],
    "/api/quant/market/analyst/{ticker}": ["/api/quant/market/analyst/EUNL.DE"],
    "/api/quant/correlation/rolling": ["/api/quant/correlation/rolling?a=EUNL.DE&b=MINE.DE&days=20"],
    "/api/quant/experiments/{experiment_id}/runs": ["/api/quant/experiments/{mine:experiment}/runs"],
    "/api/attribution/runs/{run_id}": ["/api/attribution/runs/{mine:run}"],
}

_MONTH = {"year": TODAY.year, "month": TODAY.month}
_EXPENSE = {"date": TODAY.isoformat(), "amount": "-1.00", "description": "minex tried"}
_SUB = {"name": "minex tried", "amount": "1", "next_due_date": TODAY.isoformat()}
_INCOME = {"name": "minex tried", "amount": "1", "next_date": TODAY.isoformat()}
_INVOICE = {"issuer": "minex tried", "amount": "1"}
_HOLDING = {"name": "minex tried", "quantity": "1", "avg_buy_price": "1"}
_CATEGORY = {"name": "minex tried"}

#: (method, route template, URL, JSON body, expected status). ``{x}`` is the other person's row id.
WRITES: list[tuple[str, str, str, object, int]] = [
    ("PUT", "/api/portfolio/holdings/{holding_id}", "/api/portfolio/holdings/{holding}", _HOLDING, 404),
    ("DELETE", "/api/portfolio/holdings/{holding_id}", "/api/portfolio/holdings/{holding}", None, 404),
    ("DELETE", "/api/portfolio/watchlist/{item_id}", "/api/portfolio/watchlist/{watch}", None, 404),
    ("PUT", "/api/budget/expenses/{expense_id}", "/api/budget/expenses/{expense}", _EXPENSE, 404),
    ("DELETE", "/api/budget/expenses/{expense_id}", "/api/budget/expenses/{expense}", None, 404),
    ("PUT", "/api/budget/subscriptions/{subscription_id}", "/api/budget/subscriptions/{sub}", _SUB, 404),
    ("DELETE", "/api/budget/subscriptions/{subscription_id}", "/api/budget/subscriptions/{sub}", None, 404),
    ("POST", "/api/budget/subscriptions/{subscription_id}/mark-paid", "/api/budget/subscriptions/{sub}/mark-paid", {}, 404),
    ("PUT", "/api/budget/income-sources/{income_source_id}", "/api/budget/income-sources/{income}", _INCOME, 404),
    ("DELETE", "/api/budget/income-sources/{income_source_id}", "/api/budget/income-sources/{income}", None, 404),
    ("PUT", "/api/budget/invoices/{invoice_id}", "/api/budget/invoices/{invoice}", _INVOICE, 404),
    ("DELETE", "/api/budget/invoices/{invoice_id}", "/api/budget/invoices/{invoice}", None, 404),
    ("POST", "/api/budget/invoices/{invoice_id}/mark-paid", "/api/budget/invoices/{invoice}/mark-paid", {}, 404),
    ("POST", "/api/budget/invoices/{invoice_id}/mark-unpaid", "/api/budget/invoices/{invoice}/mark-unpaid", None, 404),
    ("PUT", "/api/budget/categories/{category_id}", "/api/budget/categories/{category}", _CATEGORY, 404),
    ("DELETE", "/api/budget/categories/{category_id}", "/api/budget/categories/{category}", None, 404),
    ("DELETE", "/api/budget/rules/{rule_id}", "/api/budget/rules/{rule}", None, 404),
    ("PUT", "/api/budget/envelopes/{category_id}", "/api/budget/envelopes/{category}", {**_MONTH, "budgeted_amount": "5"}, 404),
    ("POST", "/api/budget/envelopes/cover", "/api/budget/envelopes/cover",
     {**_MONTH, "from_category_id": "{category}", "to_category_id": "{category}", "amount": "1"}, 404),
    ("POST", "/api/budget/expenses", "/api/budget/expenses", {**_EXPENSE, "category_id": "{category}"}, 404),
    ("POST", "/api/budget/subscriptions", "/api/budget/subscriptions", {**_SUB, "category_id": "{category}"}, 404),
    ("POST", "/api/budget/rules", "/api/budget/rules", {"pattern": "minex", "category_id": "{category}"}, 404),
    ("POST", "/api/quant/experiments/{experiment_id}/run", "/api/quant/experiments/{experiment}/run", None, 404),
    ("DELETE", "/api/auth/passkey/credentials/{credential_id}", "/api/auth/passkey/credentials/{passkey}", None, 404),
    ("POST", "/api/attribution/brinson", "/api/attribution/brinson", {**PERIOD, "portfolio_id": "{portfolio}"}, 404),
    ("POST", "/api/attribution/factor", "/api/attribution/factor", {**PERIOD, "portfolio_id": "{portfolio}"}, 404),
    # Writes without a foreign id: they succeed, and must leave everybody else's rows alone.
    ("POST", "/api/portfolio/holdings", "/api/portfolio/holdings", {**_HOLDING, "isin": "DE0007664039"}, 200),
    ("POST", "/api/portfolio/watchlist", "/api/portfolio/watchlist", {"name": "minex tried", "ticker": "OWNT.DE"}, 200),
    ("PUT", "/api/portfolio/target-allocation", "/api/portfolio/target-allocation",
     [{"asset_type": "equities", "target_pct": 100, "tolerance_pct": 5}], 200),
    ("POST", "/api/budget/income-sources", "/api/budget/income-sources", _INCOME, 200),
    ("POST", "/api/budget/invoices", "/api/budget/invoices", _INVOICE, 200),
    ("POST", "/api/budget/categories", "/api/budget/categories", _CATEGORY, 200),
    ("POST", "/api/budget/categorize/run", "/api/budget/categorize/run", None, 200),
    ("POST", "/api/quant/experiments", "/api/quant/experiments", {"name": "minex tried", "universe": ["EUNL.DE"]}, 200),
    ("POST", "/api/quant/graveyard", "/api/quant/graveyard", {"name": "minex tried", "reason": "x"}, 200),
    ("POST", "/api/quant/backtest/run", "/api/quant/backtest/run", {"ticker": "EUNL.DE", "years": 2}, 200),
    ("PUT", "/api/me/retirement", "/api/me/retirement", {"age": 40, "retire_age": 67, "monthly_need": 100}, 200),
    ("PUT", "/api/me/preferences", "/api/me/preferences", {"sections": ["holdings"]}, 200),
    ("PUT", "/api/me/dkb", "/api/me/dkb", {"username": "minex-login", "pin": "12345"}, 200),
    ("POST", "/api/me/dkb/sync", "/api/me/dkb/sync", None, 200),
    ("GET", "/api/me/dkb/sync/status", "/api/me/dkb/sync/status?session_id=owner-session", None, 404),
    ("DELETE", "/api/me/dkb", "/api/me/dkb", None, 200),
    ("POST", "/api/errors/client", "/api/errors/client", {"message": "minex crash"}, 200),
    ("POST", "/api/auth/invite/check", "/api/auth/invite/check", {"token": "no-such-token"}, 404),
    ("POST", "/api/auth/invite/accept", "/api/auth/invite/accept",
     {"token": "no-such-token", "username": "minex2", "password": "long-enough-pw"}, 404),
    ("POST", "/api/auth/passkey/register/options", "/api/auth/passkey/register/options", None, 200),
    ("POST", "/api/auth/passkey/register/verify", "/api/auth/passkey/register/verify", {"challenge": "x", "credential": {}}, 400),
    # These two end the session, so they come last.
    ("POST", "/api/auth/sessions/end-all", "/api/auth/sessions/end-all", None, 200),
    ("POST", "/api/auth/logout", "/api/auth/logout", None, 200),
]


@pytest.fixture()
def env(monkeypatch):
    """A database with three accounts and no market provider, DKB or model behind it."""
    from app.foundation.dkb import dkb_sync_service
    from app.foundation.providers.base import provider_result
    from app.foundation.providers.registry import ProviderRegistry
    from app.interface.api import dkb_member

    monkeypatch.setattr(
        ProviderRegistry, "first_success", lambda *a, **k: provider_result("registry", ok=False, error="offline")
    )
    monkeypatch.setattr("app.foundation.quant_factors.get_ff3_returns", lambda *a, **k: {"status": "failed"})
    monkeypatch.setattr("app.foundation.portfolio.isin_resolver.resolve_isin_to_ticker", lambda *a, **k: {"resolved": 0})
    monkeypatch.setattr("app.foundation.portfolio.isin_resolver._try_resolve_isin", lambda *a, **k: None)
    monkeypatch.setattr("app.foundation.ciss.current_reading", lambda: {"available": False})
    monkeypatch.setattr(dkb_sync_service, "trigger", _fake_sync)
    assert dkb_member.dkb_sync_service is dkb_sync_service
    db = _memory_db()
    db.execute(text("PRAGMA foreign_keys=ON"))  # deleting an account takes its rows along, as on the server
    app.dependency_overrides[get_db] = lambda: db
    users = {"owner": m.User(username="owner", password_hash=hash_password("owner-password"), role="admin")}
    db.add(users["owner"])
    db.commit()
    for name in ("me", "other"):
        users[name] = family.create_family_user(db, f"{name}-member", "long-enough-pw")
    for ticker in TICKERS:
        for back in range(420):
            day = TODAY - timedelta(days=back)
            close = 100 + (back % 17) + TICKERS.index(ticker)
            db.add(m.PriceCache(ticker=ticker, date=day, close=close, currency="EUR", source="test"))
    db.commit()
    yield db, users
    app.dependency_overrides.clear()
    _wealth_cache.clear()


def _fake_sync(db, user_id):
    from app.foundation.dkb.models import SyncSession

    return SyncSession(session_id=f"session-{user_id}", user_id=user_id, state="confirmed", message="ok")


def _client(user) -> TestClient:
    c = TestClient(app)
    c.cookies.set(auth.COOKIE_NAME, create_token(user.id, {"username": user.username, "session_version": user.session_version or 0}))
    return c


def _seed(db, user, who: str) -> dict[str, str]:
    """One row of everything a person can own. Returns the ids by short name."""
    tag, ticker, isin, size = PEOPLE[who]
    portfolio = db.query(m.Portfolio).filter_by(user_id=user.id).first()
    if portfolio is None:
        portfolio = m.Portfolio(user_id=user.id, name=f"{tag} portfolio")
        db.add(portfolio)
        db.flush()
    ids: dict[str, str] = {"portfolio": portfolio.id}

    def add(key: str, row):
        db.add(row)
        db.flush()
        ids[key] = row.id
        return row

    add("holding", m.Holding(portfolio_id=portfolio.id, ticker=ticker, isin=isin, name=f"{tag} fund",
                             asset_type="etf", quantity=Decimal(7 * size), avg_buy_price=Decimal(90)))
    add("watch", m.WatchlistItem(user_id=user.id, ticker=ticker, name=f"{tag} watch"))
    add("category", m.Category(user_id=user.id, name=f"{tag} category"))
    money = Decimal(13 * size)
    add("expense", m.Expense(user_id=user.id, date=TODAY, amount=-money, description=f"{tag} coffee", category_id=ids["category"]))
    add("sub", m.Subscription(user_id=user.id, name=f"{tag} gym", amount=money, next_due_date=TODAY))
    add("income", m.IncomeSource(user_id=user.id, name=f"{tag} salary", amount=money * 100, next_date=TODAY))
    add("invoice", m.Invoice(user_id=user.id, issuer=f"{tag} bill", amount=money, due_date=TODAY))
    add("rule", m.ExpenseRule(user_id=user.id, pattern=f"{tag}shop", category_id=ids["category"]))
    add("envelope", m.EnvelopeBudget(user_id=user.id, category_id=ids["category"], budgeted_amount=money, **_MONTH))
    add("experiment", m.QuantExperiment(user_id=user.id, name=f"{tag} idea", universe_json=json.dumps([ticker])))
    add("exp_run", m.QuantExperimentRun(experiment_id=ids["experiment"], status="completed", started_at=datetime.now(UTC)))
    add("grave", m.StrategyGraveyardEntry(user_id=user.id, name=f"{tag} dead", reason=f"{tag} reason"))
    add("backtest", m.BacktestResult(user_id=user.id, ticker=ticker, strategy="trend", results_json="{}"))
    add("run", m.AttributionRun(user_id=user.id, kind="brinson", portfolio_id=portfolio.id, benchmark=f"{tag} bench",
                                date_from=TODAY, date_to=TODAY, result_json=json.dumps({"note": tag})))
    add("goal", m.Goal(user_id=user.id, title=f"{tag} goal", target_amount=money * 1000))
    add("passkey", m.PasskeyCredential(user_id=user.id, credential_id=f"{tag}-cred", public_key="x", name=f"{tag} phone"))
    add("target", m.TargetAllocation(user_id=user.id, asset_type="bonds", target_pct=float(size % 100), tolerance_pct=3))
    bank = add("dkb", m.DkbAccount(user_id=user.id, type="giro", iban=f"DE00{tag}", balance=money * 7))
    depot = add("depot", m.DkbAccount(user_id=user.id, type="depot", iban=f"DE01{tag}"))
    add("position", m.DkbPosition(account_id=depot.id, isin=SHARED_ISIN, ticker="EUNL.DE", name=f"{tag} world",
                                  quantity=Decimal(3 * size), current_value=Decimal(300 * size), current_price=Decimal(100)))
    add("booking", m.DkbTransaction(account_id=bank.id, date=TODAY, amount=-money, reference=f"{tag} rent", dedupe_hash=f"{tag}-tx"))
    add("ledger", m.ActivityLedgerEntry(user_id=user.id, source="dkb", activity_type="cashflow", date=TODAY,
                                        amount=-money, description=f"{tag} booking", dedupe_hash=f"{tag}-tx"))
    for back in (30, 20, 10):
        day = TODAY - timedelta(days=back)
        add(f"snap{back}", m.PortfolioSnapshot(user_id=user.id, portfolio_id=portfolio.id, date=day, source="dkb_mirror",
                                               total_value=Decimal(500 * size + back)))
        add(f"book{back}", m.BookPositionSnapshot(user_id=user.id, snapshot_date=day, source="dkb", account_id=depot.id,
                                                  isin=SHARED_ISIN, ticker="EUNL.DE", name=f"{tag} world",
                                                  quantity=Decimal(3 * size), current_value=Decimal(300 * size + back)))
    add("tax", m.TaxLedgerEvent(user_id=user.id, tax_year=TODAY.year, event_date=TODAY, event_type="dividend",
                                isin=SHARED_ISIN, name=f"{tag} dividend", gross_eur=money, source="dkb_sync"))
    db.commit()
    return ids


def _seed_public(db, owner) -> None:
    """What members are meant to see in common: news and the names on the owner's shortlist."""
    now = datetime.now(UTC)
    db.add(m.NewsItem(title="market news", url="https://a.example/1", source="rss", published_at=now))
    run = m.DiscoverRun(user_id=owner.id, status="completed", completed_at=now)
    db.add(run)
    db.flush()
    db.add(m.DiscoverCandidate(run_id=run.id, symbol="PICK", name="Pick AG", source="s", status="shortlisted"))
    db.add(m.Asset(symbol="EUNL", isin=SHARED_ISIN, name="World fund", exchange="XETRA"))
    db.commit()


def _owner_settings(db) -> None:
    upsert_public_settings(db, {
        "monthly_contribution_eur": 4321, "mc_goal_eur": 987654, "allocator_universe_isins": "DE0005933931",
        "freistellungsauftrag_amount": 37, "church_tax": "9", "tax_spouse_allowance": True,
    })


_STAMP = re.compile(r"\d{4}-\d\d-\d\dT[\d:.]+(Z|\+00:00)?")


def _snapshot(client, urls: list[str]) -> dict[str, str]:
    """Each URL's status and body, without request times; a ZIP is read out file by file."""
    out = {}
    for url in urls:
        _wealth_cache.clear()
        response = client.get(url)
        assert response.status_code < 500, (url, response.text[:300])
        if response.headers.get("content-type") == "application/zip":
            with zipfile.ZipFile(io.BytesIO(response.content)) as z:
                text = "\n".join(f"{n}\n{z.read(n).decode('utf-8-sig')}" for n in sorted(z.namelist()))
        else:
            text = response.text
        out[url] = f"{response.status_code} {_STAMP.sub('<time>', text)}"
    return out


def _rows_of_others(db, user_id: str) -> dict[str, str]:
    """Every stored row that is not *user_id*'s own, so any change to one shows."""
    db.expire_all()
    mine = {
        "portfolio_id": {i for (i,) in db.query(m.Portfolio.id).filter_by(user_id=user_id)},
        "account_id": {i for (i,) in db.query(m.DkbAccount.id).filter_by(user_id=user_id)},
        "experiment_id": {i for (i,) in db.query(m.QuantExperiment.id).filter_by(user_id=user_id)},
    }
    out = {}
    for model in (
        m.User, m.Portfolio, m.Holding, m.WatchlistItem, m.Category, m.Expense, m.Subscription, m.IncomeSource,
        m.Invoice, m.ExpenseRule, m.EnvelopeBudget, m.QuantExperiment, m.QuantExperimentRun, m.StrategyGraveyardEntry,
        m.BacktestResult, m.AttributionRun, m.Goal, m.PasskeyCredential, m.TargetAllocation, m.DkbAccount,
        m.DkbPosition, m.DkbTransaction, m.ActivityLedgerEntry, m.PortfolioSnapshot, m.BookPositionSnapshot,
        m.TaxLedgerEvent, m.UserPreference,
    ):
        columns = [c.name for c in model.__table__.columns]
        for row in db.query(model):
            owner_column = next((c for c in ("user_id", *mine) if c in columns), None)
            owner_value = row.id if model is m.User else getattr(row, owner_column or "id")
            if owner_value == user_id or owner_value in mine.get(owner_column or "", set()):
                continue
            key = f"{model.__name__}:{getattr(row, 'id', None) or getattr(row, 'user_id', None)}"
            out[key] = str({c: getattr(row, c) for c in columns})
    return out


def _fill(value, ids: dict[str, str]):
    if isinstance(value, str):
        return re.sub(r"\{(?:mine:)?(\w+)\}", lambda match: ids[match.group(1)], value)
    if isinstance(value, dict):
        return {k: _fill(v, ids) for k, v in value.items()}
    return value


def test_every_member_operation_has_an_isolation_case():
    reachable = set()
    for path, operations in app.openapi()["paths"].items():
        for method in operations:
            if family.is_allowed(method, re.sub(r"\{[^}]+\}", "x", path)):
                reachable.add((method.upper(), path))
    covered = {("GET", path) for path in READS} | {(method, path) for method, path, *_ in WRITES}
    assert reachable - covered == set(), "add these to READS or WRITES"
    assert covered - reachable == set(), "these are no longer member operations"


def test_a_members_reads_do_not_change_when_others_add_data(env):
    db, users = env
    mine = _seed(db, users["me"], "me")
    _seed_public(db, users["owner"])
    urls = [_fill(url, mine) for templates in READS.values() for url in templates]
    client = _client(users["me"])
    _snapshot(client, urls)  # the first read mirrors the depot into holdings
    before = _snapshot(client, urls)
    assert all(text.startswith("200 ") for text in before.values()), {u: t[:200] for u, t in before.items() if t[:4] != "200 "}
    assert "minex" in before["/api/me/export"]

    for who in ("owner", "other"):
        _seed(db, users[who], who)
        theirs = _client(users[who])
        # Warm every cache with their figures before the member reads again.
        _snapshot(theirs, ["/api/portfolio/wealth", "/api/portfolio/snapshots", "/api/quant/portfolio/risk"])
    _owner_settings(db)
    after = _snapshot(client, urls)
    for url in urls:
        assert "ownerx" not in after[url] and "otherx" not in after[url], url
        assert after[url] == before[url], url


def test_a_member_cannot_change_anybody_elses_rows(env):
    db, users = env
    _seed(db, users["me"], "me")
    _seed_public(db, users["owner"])
    targets = {who: _seed(db, users[who], who) for who in ("owner", "other")}
    before = _rows_of_others(db, users["me"].id)
    client = _client(users["me"])
    for method, _route, url, body, expected in WRITES:
        for who, ids in targets.items():
            response = client.request(method, _fill(url, ids), json=_fill(body, ids))
            assert response.status_code == expected, (who, method, url, response.status_code, response.text[:300])
            assert "ownerx" not in response.text and "otherx" not in response.text, (who, method, url)
            after = _rows_of_others(db, users["me"].id)
            assert {k for k in before if before[k] != after.get(k)} == set(), (who, method, url)
            assert set(after) == set(before), (who, method, url, set(after) ^ set(before))
            if expected == 200:
                break  # no foreign id in it: once is enough


# ---------------------------------------------------------------------------
# The other direction: what a member has never reaches the owner's own views
# ---------------------------------------------------------------------------


def _depot(db, user, who: str) -> m.DkbAccount:
    return db.query(m.DkbAccount).filter_by(user_id=user.id, iban=f"DE01{PEOPLE[who][0]}").one()


def test_a_members_bank_updates_stay_off_the_owners_attention_list(env):
    db, users = env
    for who in ("owner", "me"):
        _seed(db, users[who], who)
    db.add(m.ApiKey(service="dkb", key_encrypted="x"))
    db.add(m.DkbSyncLog(user_id=users["owner"].id, session_id="a", state="failed", message="ownerx bank said no",
                        created_at=datetime.now(UTC) - timedelta(hours=2)))
    db.add(m.DkbSyncLog(user_id=users["me"].id, session_id="b", state="failed", message="minex bank said no"))
    db.commit()
    text_ = _client(users["owner"]).get("/api/settings/attention").text
    assert "ownerx bank said no" in text_
    assert "minex" not in text_
    # A member's later success does not hide that the owner's bank failed.
    db.add(m.DkbSyncLog(user_id=users["me"].id, session_id="c", state="confirmed", message="ok"))
    db.commit()
    assert "ownerx bank said no" in _client(users["owner"]).get("/api/settings/attention").text


def test_a_members_backtests_stay_out_of_the_owners_evidence(env):
    db, users = env
    db.add(m.TrialLedgerEntry(context="quant_backtest", trial_key="ownerx-trial", metadata_json={"family": "owner:trend"}))
    db.add(m.TrialLedgerEntry(context=f"backtest_member:{users['me'].id}", trial_key="minex-trial",
                              metadata_json={"family": "MINE.DE:trend"}))
    db.commit()
    owner = _client(users["owner"])
    summary = owner.get("/api/evidence/n-trials")
    ledger = owner.get("/api/evidence/trial-ledger")
    assert summary.status_code == 200 and ledger.status_code == 200
    assert "ownerx-trial" in ledger.text
    for response in (summary, ledger):
        assert "minex" not in response.text and "backtest_member" not in response.text
    assert summary.json()["raw_count"] == 1
    assert quant_metrics.n_search_families(db) == 1
    assert [family_ for family_ in quant_metrics.n_trials_by_family(db)] != []
    assert "MINE.DE:trend" not in quant_metrics.n_trials_by_family(db)


def test_the_owners_dkb_repair_report_leaves_member_depots_out(env):
    db, users = env
    for who in ("owner", "me"):
        _seed(db, users[who], who)
        db.add(m.DkbPosition(account_id=_depot(db, users[who], who).id, isin=f"DE000{who.upper():X<7}", name=f"{PEOPLE[who][0]}",
                             quantity=Decimal(1), current_value=Decimal(1)))
    db.commit()
    response = _client(users["owner"]).post("/api/admin/repair/dkb-data", json={"dry_run": True, "use_external_lookup": False})
    assert response.status_code == 200, response.text
    assert "ownerx" in response.text or "DE000OWNER" in response.text
    assert "minex" not in response.text and "DE000MEXXXX" not in response.text and "MINE.DE" not in response.text


def test_a_members_stale_prices_are_counted_but_not_named(env, monkeypatch):
    db, users = env
    for who in ("owner", "me"):
        _seed(db, users[who], who)
    db.query(m.PriceCache).filter(m.PriceCache.ticker.in_(["OWNT.DE", "MINE.DE"]),
                                  m.PriceCache.date > TODAY - timedelta(days=20)).delete()
    db.commit()
    monkeypatch.setattr(control_center, "_is_postgres", lambda _db: True)
    items: list = []
    control_center._price_items(db, datetime.now(UTC), items)
    [item] = items
    assert "OWNT.DE" in item.detail
    assert "MINE.DE" not in item.detail
    assert "family" in item.detail


def test_the_guard_judges_the_path_the_router_matches(env, monkeypatch):
    """``request.url.path`` stops at a decoded ``?``, so it can name a shorter, allowed route."""
    db, users = env
    request = Request({"type": "http", "method": "GET", "scheme": "http", "server": ("testserver", 80),
                       "path": "/api/me?/closed", "query_string": b"",
                       "headers": [(b"cookie", f"{auth.COOKIE_NAME}=x".encode())]})
    assert request.url.path == "/api/me"
    monkeypatch.setattr(auth, "current_user_optional", lambda *_: users["me"])
    with pytest.raises(HTTPException) as refused:
        auth.family_guard(request, db)
    assert refused.value.status_code == 403


def test_one_family_account_cannot_hog_the_server_with_calculations(env):
    db, users = env
    limiter.reset()
    run = ("/api/quant/backtest/run", {"ticker": "EUNL.DE", "years": 2})
    mine = _client(users["me"])
    codes = [mine.post(run[0], json=run[1]).status_code for _ in range(11)]
    assert codes == [200] * 10 + [429]
    # Someone else's account and the owner are not slowed by it.
    assert _client(users["other"]).post(run[0], json=run[1]).status_code == 200
    assert _client(users["owner"]).post(run[0], json=run[1]).status_code == 200
    assert mine.get("/api/me").status_code == 200
    limiter.reset()


def test_every_slow_member_call_is_limited():
    assert family.heavy_limit("POST", "/api/budget/categorize/run") == "10/minute"
    assert family.heavy_limit("GET", "/api/market/history/EUNL.DE") == "120/minute"
    assert family.heavy_limit("GET", "/api/me") is None
