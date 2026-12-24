"""Research and decision jobs run for the full app's users, never for a family member."""
from __future__ import annotations

from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from app.foundation import family
from app.foundation.models.entities import Nudge, User
from conftest import _memory_db


class _Scheduler:
    """Keeps the registered functions, so a test can run one."""

    def __init__(self) -> None:
        self.jobs: dict[str, object] = {}

    def add_job(self, fn, trigger=None, *, id, **_kw):
        self.jobs[id] = fn
        return SimpleNamespace(id=id)


@pytest.fixture()
def people(monkeypatch):
    db = _memory_db()
    owner = User(username="owner", password_hash="x", role="admin")
    db.add(owner)
    db.commit()
    family.create_family_user(db, "mum", "mum-password-1")
    monkeypatch.setattr(db, "close", lambda: None)
    monkeypatch.setattr("app.foundation.core.db.SessionLocal", lambda: db)
    monkeypatch.setattr("app.worker.SessionLocal", lambda: nullcontext(db))
    return db, owner.id


def _register(name: str, scheduler: _Scheduler) -> None:
    if name == "discover_refresh":
        from app.decision.discover.jobs import register_discover_refresh_job as register
    elif name == "ladder_evidence":
        from app.decision.graduation.jobs import register_ladder_evidence_job as register
    else:
        from app.decision.llm_portfolio.jobs import register_llm_portfolio_review_jobs as register
    register(scheduler)


@pytest.mark.parametrize(("job", "work"), [
    ("discover_refresh", "app.decision.discover.orchestrator.submit_discover_job"),
    ("ladder_evidence", "app.decision.graduation.ladder.run_ladder"),
    ("llm_mandate_a_review", "app.decision.llm_portfolio.review.run_mandate_review"),
])
def test_a_job_does_its_work_for_the_owner_only(people, monkeypatch, job, work):
    _db, owner = people
    seen: list[str] = []

    def record(_db, user_id, *_args, **_kw):
        seen.append(user_id)
        return {"candidates": [], "satellite_weight_pct": 0.0}

    monkeypatch.setattr(work, record)
    scheduler = _Scheduler()
    _register(job, scheduler)
    scheduler.jobs[job]()
    assert seen == [owner]


def test_the_monthly_plan_and_the_failure_bell_skip_members(people, monkeypatch):
    from app.decision import monthly_plan_store
    from app.foundation.jobs import _alert_job_failure

    db, owner = people
    planned: list[str] = []
    monkeypatch.setattr(monthly_plan_store, "snapshot_monthly_plan", lambda _db, user_id, now=None: planned.append(user_id))
    monthly_plan_store.snapshot_missing_months(db)
    _alert_job_failure(db, "some_job", "boom")
    assert planned == [owner] and [n.user_id for n in db.query(Nudge).all()] == [owner]


def test_no_scheduled_job_of_the_decision_layer_loops_over_every_account():
    """A new job that needs every account (prices, position snapshots) lives in foundation and says why."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "app"
    loops = [
        str(path.relative_to(root)) for path in (root / "decision").rglob("*.py")
        if "query(User).all()" in path.read_text() or "query(User.id).all()" in path.read_text()
    ]
    assert loops == []
