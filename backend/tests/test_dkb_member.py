from contextlib import nullcontext
from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.foundation import auth, family
from app.foundation.core.db import get_db
from app.foundation.core.security import create_token, hash_password
from app.foundation.dkb import dkb_sync_service, member_credentials
from app.foundation.dkb import service as dkb_service
from app.foundation.models.entities import (
    ActivityLedgerEntry,
    ConnectedAccount,
    DkbSyncLog,
    Expense,
    User,
    UserDkbCredential,
)
from app.foundation.settings import set_secret
from app.main import app
from conftest import _memory_db


class _FakeAdapter:
    made: list["_FakeAdapter"] = []

    def __init__(self, url, blz, username, pin, **kw):
        self.username, self.pin, self.system_id = username, pin, kw.get("system_id")
        _FakeAdapter.made.append(self)


@pytest.fixture()
def env(monkeypatch):
    db = _memory_db()
    app.dependency_overrides[get_db] = lambda: db
    owner = User(username="owner", password_hash=hash_password("owner-password"), role="admin")
    db.add(owner)
    db.commit()
    _FakeAdapter.made = []
    monkeypatch.setattr(dkb_service, "DkbFinTSAdapter", _FakeAdapter)
    monkeypatch.setattr(dkb_sync_service, "_run_sync", lambda *a, **k: None)
    monkeypatch.setattr(dkb_sync_service, "_persist_session_logs", lambda *a, **k: None)
    yield db, owner
    app.dependency_overrides.clear()


def _client(db, user):
    c = TestClient(app)
    c.cookies.set(
        auth.COOKIE_NAME,
        create_token(user.id, {"username": user.username, "session_version": user.session_version or 0}),
    )
    return c


def test_allow_list_has_only_the_members_own_dkb_routes():
    assert family.is_allowed("PUT", "/api/me/dkb")
    assert family.is_allowed("POST", "/api/me/dkb/sync")
    assert not family.is_allowed("POST", "/api/dkb/sync")
    assert not family.is_allowed("GET", "/api/dkb/provider/status")
    assert not family.is_allowed("POST", "/api/dkb/diagnostics/fints/selftest")


def test_login_is_saved_encrypted_never_returned_and_removable(env):
    db, _ = env
    mum = family.create_family_user(db, "mum", "mum-password-1")
    mc = _client(db, mum)
    assert mc.get("/api/me/dkb").json() == {"connected": False, "last_synced": None}
    r = mc.put("/api/me/dkb", json={"username": "mum-login", "pin": "987654"})
    assert r.status_code == 200 and r.json()["connected"] is True
    assert "987654" not in r.text and "mum-login" not in r.text
    stored = db.query(UserDkbCredential).one().secret_enc
    assert "987654" not in stored and "mum-login" not in stored
    assert member_credentials.load(db, mum.id) == ("987654", {"username": "mum-login"})
    assert mc.delete("/api/me/dkb").status_code == 200
    assert mc.get("/api/me/dkb").json()["connected"] is False
    assert db.query(UserDkbCredential).count() == 0


def test_members_are_isolated_and_the_owner_route_is_closed(env):
    db, owner = env
    mum = family.create_family_user(db, "mum", "mum-password-1")
    dad = family.create_family_user(db, "dad", "dad-password-1")
    _client(db, mum).put("/api/me/dkb", json={"username": "m", "pin": "1111"})
    assert _client(db, dad).get("/api/me/dkb").json()["connected"] is False
    assert member_credentials.load(db, dad.id) is None
    # the owner's global endpoints are not reachable by a member
    mc = _client(db, mum)
    assert mc.post("/api/dkb/sync").status_code == 403
    assert mc.get("/api/dkb/provider/status").status_code == 403
    # and the owner has no use for the member endpoints
    assert _client(db, owner).get("/api/me/dkb").status_code == 403


def test_member_sync_uses_own_login_and_never_the_owners(env):
    db, owner = env
    set_secret(db, "dkb", "owner-pin", meta={"username": "owner-login"})
    mum = family.create_family_user(db, "mum", "mum-password-1")
    mc = _client(db, mum)
    # no own login: fails, does NOT fall back to the owner's secret
    r = mc.post("/api/me/dkb/sync")
    assert r.json()["state"] == "failed" and not _FakeAdapter.made
    mc.put("/api/me/dkb", json={"username": "mum-login", "pin": "123456"})
    r = mc.post("/api/me/dkb/sync")
    assert r.json()["state"] == "pending_tan" and r.json()["logs"] == []
    assert (_FakeAdapter.made[-1].username, _FakeAdapter.made[-1].pin) == ("mum-login", "123456")
    assert "123456" not in r.text
    # the owner still syncs with the global login
    dkb_sync_service.trigger(db, owner.id, force=True)
    assert (_FakeAdapter.made[-1].username, _FakeAdapter.made[-1].pin) == ("owner-login", "owner-pin")


def test_sync_session_can_only_be_read_by_its_starter(env):
    db, _ = env
    mum = family.create_family_user(db, "mum", "mum-password-1")
    dad = family.create_family_user(db, "dad", "dad-password-1")
    mc = _client(db, mum)
    mc.put("/api/me/dkb", json={"username": "m", "pin": "1111"})
    sid = mc.post("/api/me/dkb/sync").json()["session_id"]
    assert mc.get("/api/me/dkb/sync/status", params={"session_id": sid}).status_code == 200
    assert _client(db, dad).get("/api/me/dkb/sync/status", params={"session_id": sid}).status_code == 404


def test_system_id_is_kept_per_member_and_resaving_resets_it(env):
    db, _ = env
    mum = family.create_family_user(db, "mum", "mum-password-1")
    member_credentials.save(db, mum.id, "m", "1111")
    member_credentials.set_system_id(db, mum.id, "fints_system_id", "SYS1")
    assert member_credentials.load(db, mum.id)[1]["fints_system_id"] == "SYS1"
    member_credentials.save(db, mum.id, "m", "2222")
    assert "fints_system_id" not in member_credentials.load(db, mum.id)[1]
    assert member_credentials.remove(db, mum.id) is True
    assert member_credentials.remove(db, mum.id) is False


def test_sync_feeds_member_holdings_and_removal_forgets_only_synced_data(env, monkeypatch):
    from datetime import date
    from decimal import Decimal

    from app.foundation.models.entities import DkbAccount, Expense, Holding
    from app.foundation.portfolio_service import main_portfolio

    db, _ = env
    mum = family.create_family_user(db, "mum", "mum-password-1")
    monkeypatch.setattr("app.foundation.core.db.SessionLocal", lambda: db)
    snapshot = {
        "accounts": [{"iban": "DE00MUM", "type": "depot", "balance": Decimal("1000")}],
        "transactions": [{"iban": "DE00MUM", "date": date(2026, 12, 1), "amount": Decimal("-12.5"), "reference": "Coffee"}],
        "positions": [{"iban": "DE00MUM", "isin": "IE00B4L5Y983", "name": "World ETF", "quantity": Decimal("10"),
                       "avg_buy_price": Decimal("80"), "current_price": Decimal("90"), "current_value": Decimal("900")}],
    }
    dkb_sync_service.persist_snapshot(db, mum.id, snapshot)
    portfolio = main_portfolio(db, mum.id)
    db.add(Holding(portfolio_id=portfolio.id, ticker="MANUAL", name="By hand", asset_type="stock",
                   quantity=Decimal("1"), avg_buy_price=Decimal("5"), source="manual"))
    db.commit()
    synced = db.query(Holding).filter(Holding.source.in_(["dkb_sync", "broker_sync"])).count()
    assert synced == 1 and db.query(Expense).filter_by(user_id=mum.id, source="dkb_auto").count() == 1

    mc = _client(db, mum)
    mc.put("/api/me/dkb", json={"username": "m", "pin": "1111"})
    assert mc.delete("/api/me/dkb").status_code == 200
    assert db.query(DkbAccount).filter_by(user_id=mum.id).count() == 0
    assert db.query(Expense).filter_by(user_id=mum.id, source="dkb_auto").count() == 0
    left = db.query(Holding).all()
    assert [h.ticker for h in left] == ["MANUAL"]


def test_blank_login_is_refused_and_cached_session_stays_pollable(env):
    from datetime import UTC, datetime

    from app.foundation.models.entities import DkbAccount

    db, _ = env
    mum = family.create_family_user(db, "mum", "mum-password-1")
    mc = _client(db, mum)
    assert mc.put("/api/me/dkb", json={"username": "   ", "pin": "1111"}).status_code == 422
    assert mc.put("/api/me/dkb", json={"username": "m", "pin": "  "}).status_code == 422
    assert db.query(UserDkbCredential).count() == 0
    mc.put("/api/me/dkb", json={"username": " m ", "pin": " 1111 "})
    assert member_credentials.load(db, mum.id) == ("1111", {"username": "m"})
    db.add(DkbAccount(user_id=mum.id, type="depot", iban="DE1", last_synced=datetime.now(UTC)))
    db.commit()
    r = mc.post("/api/me/dkb/sync")
    assert r.json()["state"] == "cached"
    assert mc.get("/api/me/dkb/sync/status", params={"session_id": r.json()["session_id"]}).status_code == 200


def test_two_people_with_the_same_transaction_both_sync(env):
    # A joint account: both see the same booking. The expense hash is per person, not global.
    db, _ = env
    mum = family.create_family_user(db, "mum", "mum-password-1")
    dad = family.create_family_user(db, "dad", "dad-password-1")

    def snapshot():
        return {
            "accounts": [{"type": "giro", "iban": "DE00JOINT", "balance": Decimal("100")}],
            "transactions": [{"iban": "DE00JOINT", "date": date(2026, 12, 1), "amount": Decimal("-42.10"), "reference": "Markt"}],
        }

    dkb_sync_service.persist_snapshot(db, mum.id, snapshot())
    dkb_sync_service.persist_snapshot(db, dad.id, snapshot())
    dkb_sync_service.persist_snapshot(db, dad.id, snapshot())

    assert [e.user_id for e in db.query(Expense).order_by(Expense.user_id)] == sorted([mum.id, dad.id])


def test_a_signed_in_member_can_open_an_invite_for_someone_else():
    assert family.is_allowed("POST", "/api/auth/invite/check")
    assert family.is_allowed("POST", "/api/auth/invite/accept")
    assert not family.is_allowed("POST", "/api/family/invites")


def _snapshot(**over):
    base = {
        "accounts": [
            {"type": "giro", "iban": "DE1", "balance": Decimal("1000"), "currency": "EUR"},
            {"type": "depot", "iban": "DEPOT", "balance": Decimal("0"), "currency": "EUR"},
        ],
        "transactions": [
            {"iban": "DE1", "date": date(2026, 12, 20), "amount": Decimal("-2.50"), "currency": "EUR", "reference": "Baecker"},
        ],
        "positions": [{
            "iban": "DEPOT", "isin": "IE00B4L5Y983", "name": "ISHSIII-CORE MSCI WLD", "quantity": Decimal("10"),
            "avg_buy_price": Decimal("100"), "current_price": Decimal("110"), "current_value": Decimal("1100"),
        }],
    }
    return {**base, **over}


@pytest.fixture()
def offline(monkeypatch):
    """What follows a sync and would reach the network."""
    monkeypatch.setattr("app.foundation.jobs.submit_job", lambda job: None)
    monkeypatch.setattr("app.foundation.etf_classification.classify_and_enrich", lambda *a: {})


def test_removing_the_link_removes_the_money_and_the_iban_too(env, offline):
    db, _ = env
    mum = family.create_family_user(db, "mum", "mum-password-1")
    mc = _client(db, mum)
    mc.put("/api/me/dkb", json={"username": "m", "pin": "1111"})
    mc.post("/api/portfolio/holdings", json={"name": "Own", "asset_type": "stock", "quantity": "1", "avg_buy_price": "50", "currency": "EUR"})
    dkb_sync_service.persist_snapshot(db, mum.id, _snapshot())
    assert mc.get("/api/portfolio/wealth").json()["total_value"] == 2150

    assert mc.delete("/api/me/dkb").status_code == 200
    after = mc.get("/api/portfolio/wealth").json()
    assert after["total_value"] == 50 and after["accounts"] == [] and len(after["positions"]) == 1
    assert after["cashflow_30d"]["outflow"] == 0
    assert db.query(ConnectedAccount).count() == db.query(ActivityLedgerEntry).count() == 0


def test_new_figures_show_at_once_after_a_sync_or_an_edit(env, offline):
    db, _ = env
    mum = family.create_family_user(db, "mum", "mum-password-1")
    mc = _client(db, mum)

    def total():
        return mc.get("/api/portfolio/wealth").json()["total_value"]

    assert total() == 0
    dkb_sync_service.persist_snapshot(db, mum.id, _snapshot())
    assert total() == 2100
    row = {"name": "Own", "asset_type": "stock", "quantity": "1", "avg_buy_price": "50", "currency": "EUR"}
    own = mc.post("/api/portfolio/holdings", json=row).json()["id"]
    assert total() == 2150
    mc.put(f"/api/portfolio/holdings/{own}", json={**row, "quantity": "2"})
    assert total() == 2200
    mc.delete(f"/api/portfolio/holdings/{own}")
    assert total() == 2100


def test_a_depot_that_could_not_be_read_can_be_tried_again_today(env, offline):
    db, _ = env
    mum = family.create_family_user(db, "mum", "mum-password-1")
    dkb_sync_service.persist_snapshot(db, mum.id, _snapshot(positions=[], holdings_failed_ibans=["DEPOT"]))
    assert dkb_sync_service._cached_today(db, mum.id) is False
    dkb_sync_service.persist_snapshot(db, mum.id, _snapshot())
    assert dkb_sync_service._cached_today(db, mum.id) is True


def _run(monkeypatch, db, user, fetch, link=True):
    """One background sync, start to end, against a fake bank; the session and what it stored."""
    if link:
        member_credentials.save(db, user.id, "m", "1111")
    monkeypatch.setattr("app.foundation.core.db.SessionLocal", lambda: nullcontext(db))
    service = dkb_service.DkbSyncService()
    stored: list[str] = []
    monkeypatch.setattr(service, "persist_snapshot", lambda _db, user_id, _snap: stored.append(user_id))
    adapter = _FakeAdapter("", "", "m", "1111")
    adapter.member_user_id = user.id
    adapter.fetch_snapshot = lambda state_callback: fetch(service, session, state_callback)
    session = service._session("pending_tan", "", "fints", user.id)
    service._sessions[session.session_id] = session
    service._run_sync(session.session_id, adapter, user.id)
    return service, session, stored


@pytest.mark.parametrize(("unread", "removed"), [(["DEPOT"], False), ([], False), ([], True)])
def test_a_finished_sync_says_whether_the_depot_is_missing(monkeypatch, unread, removed):
    db = _memory_db()
    mum = family.create_family_user(db, "mum", "mum-password-1")
    _, session, stored = _run(
        monkeypatch, db, mum, lambda *a: _snapshot(holdings_failed_ibans=unread), link=not removed)
    # A link removed while the bank was answering stays removed: nothing is stored.
    assert (session.state, session.depot_unread, stored) == (
        ("failed", False, []) if removed else ("confirmed", bool(unread), [mum.id])
    )


def test_an_unread_account_is_a_note_not_a_state_and_can_be_tried_again(monkeypatch):
    """The status answer has no "warning" state: it failed on it, and the page said the update had not worked."""
    db = _memory_db()
    mum = family.create_family_user(db, "mum", "mum-password-1")
    seen: list[str] = []

    def bank(_service, session, callback):
        callback("waiting_for_push", "Confirm in the app")
        callback("warning", "Could not read balance for giro ...1")
        seen.append(session.state)
        return _snapshot(errors=[{"op": "get_balance", "account": "...1", "message": "x"}])

    service, session, stored = _run(monkeypatch, db, mum, bank)
    assert seen == ["waiting_for_push"] and "Could not read balance" in str(session.logs)
    assert (session.state, session.depot_unread, stored) == ("confirmed", True, [mum.id])
    dkb_service.DkbSyncService.persist_snapshot(service, db, mum.id, {"accounts": _snapshot()["accounts"]})
    assert service._cached_today(db, mum.id) is False
    service._incomplete.clear()
    assert service._cached_today(db, mum.id) is True


def test_a_link_replaced_during_the_update_drops_the_old_answer_and_its_log(monkeypatch):
    db = _memory_db()
    mum = family.create_family_user(db, "mum", "mum-password-1")

    def bank(service, _session, _callback):
        service.cancel(mum.id)  # removed, and entered again with another login
        return _snapshot()

    _, session, stored = _run(monkeypatch, db, mum, bank)
    assert (session.state, stored, db.query(DkbSyncLog).count()) == ("failed", [], 0)


def test_a_second_tap_joins_the_running_update(env):
    db, _ = env
    mum = family.create_family_user(db, "mum", "mum-password-1")
    mc = _client(db, mum)
    mc.put("/api/me/dkb", json={"username": "m", "pin": "1111"})
    first, second = (mc.post("/api/me/dkb/sync").json()["session_id"] for _ in range(2))
    assert first == second and len(_FakeAdapter.made) == 1
    mc.put("/api/me/dkb", json={"username": "m2", "pin": "2222"})  # a new login starts its own
    assert mc.post("/api/me/dkb/sync").json()["session_id"] != first


def test_another_login_drops_the_old_figures_and_a_new_pin_keeps_them(env, offline):
    db, _ = env
    mum = family.create_family_user(db, "mum", "mum-password-1")
    mc = _client(db, mum)
    mc.put("/api/me/dkb", json={"username": "m", "pin": "1111"})
    dkb_sync_service.persist_snapshot(db, mum.id, _snapshot())

    mc.put("/api/me/dkb", json={"username": "m", "pin": "2222"})  # the PIN changed, the bank customer did not
    assert mc.get("/api/portfolio/wealth").json()["total_value"] == 2100
    assert mc.post("/api/me/dkb/sync").json()["state"] == "cached"

    mc.put("/api/me/dkb", json={"username": "other", "pin": "3333"})
    assert mc.get("/api/portfolio/wealth").json()["total_value"] == 0
    assert mc.post("/api/me/dkb/sync").json()["state"] == "pending_tan"  # not "already updated today"


def test_an_old_logins_answer_never_reaches_the_new_login(monkeypatch):
    """The old sync was set up just before the login changed, so nobody could mark it as cancelled."""
    db = _memory_db()
    mum = family.create_family_user(db, "mum", "mum-password-1")

    def bank(*_):
        member_credentials.save(db, mum.id, "m2", "2222")
        return _snapshot(system_id="old-system")

    _, session, stored = _run(monkeypatch, db, mum, bank)
    assert (session.state, stored) == ("failed", [])
    assert "fints_system_id" not in member_credentials.load(db, mum.id)[1]


def test_two_taps_at_the_same_moment_send_one_approval(env, monkeypatch):
    db, _ = env
    mum = family.create_family_user(db, "mum", "mum-password-1")
    member_credentials.save(db, mum.id, "m", "1111")
    service = dkb_service.DkbSyncService()
    started: list[str] = []
    monkeypatch.setattr(service, "_run_sync", lambda session_id, *_: started.append(session_id))
    sessions = []

    def second_tap(*_):  # lands after the first tap saw nothing running, and before it started
        monkeypatch.setattr(service, "_cached_today", lambda *_: False)
        sessions.append(service.trigger(db, mum.id))
        return False

    monkeypatch.setattr(service, "_cached_today", second_tap)
    sessions.append(service.trigger(db, mum.id))
    assert sessions[0] is sessions[1] and started == [sessions[0].session_id]


def test_an_update_whose_link_is_removed_at_the_end_does_not_say_done(monkeypatch):
    db = _memory_db()
    mum = family.create_family_user(db, "mum", "mum-password-1")

    def bank(service, _session, _callback):
        stored = service.persist_snapshot
        # Removed right after the figures were stored, and before the update says it is done.
        monkeypatch.setattr(service, "persist_snapshot", lambda *a: (stored(*a), service.cancel(mum.id)))
        return _snapshot(holdings_failed_ibans=["DEPOT"])

    service, session, _ = _run(monkeypatch, db, mum, bank)
    assert (session.state, service._incomplete) == ("failed", set())
