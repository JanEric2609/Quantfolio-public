"""The funded promotion ledger (roadmap L-E2): a frozen registry, born-date filtering, display only."""
from datetime import date, timedelta

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.decision.desk.prereg import CELLS, PREREG_HASH
from app.decision.desk.prereg_events import EVENT_CELLS, EVENT_HASH
from app.foundation.core.db import Base
from app.foundation.models.entities import ForwardLabDaily, ForwardLabSnapshot
from app.interface.api.algo import _funded_observations
from app.lab.algo_lab import FUNDED_REGISTRY, funded_ledger
from app.lab.algo_lab import funded as fl
from app.lab.forward_lab.signals import SIGNAL_NAMES


def _memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


def test_registry_is_append_only():
    """Editing or removing an entry breaks the ledger's guarantee. Append new ones; never change these."""
    first = [(c.key, c.family, c.scale, c.born, c.mass) for c in FUNDED_REGISTRY[:26]]
    assert [f[0] for f in first[:13]] == [*SIGNAL_NAMES, "llm", "rules"]
    assert {f[3] for f in first} == {date(2026, 12, 28)} and {f[4] for f in first} == {1 / 40}
    assert {c.key: c.scale for c in FUNDED_REGISTRY if c.family != "desk"} == dict.fromkeys(
        [*SIGNAL_NAMES, "llm", "rules"], 0.03)
    assert len({c.key for c in FUNDED_REGISTRY}) == len(FUNDED_REGISTRY)
    assert sum(c.mass for c in FUNDED_REGISTRY) <= 1


def test_every_desk_cell_is_funded_under_the_current_registration():
    """A changed desk spec has a new hash: it needs a new, funded entry, not an edit of the old one."""
    by_key = {c.key: c for c in FUNDED_REGISTRY}
    assert {k for k, c in by_key.items() if c.family == "desk"} == {*CELLS, *EVENT_CELLS}
    assert all(by_key[c].rule_hash == PREREG_HASH for c in CELLS)
    assert all(by_key[c].rule_hash == EVENT_HASH for c in EVENT_CELLS)


def test_evidence_grows_with_gains_and_passes_only_at_the_bar():
    empty = funded_ledger({})
    assert empty["spent"] <= 1 and all(r["evidence"] == 1.0 and r["observations"] == 0 for r in empty["rows"])
    wins = [(str(i), fl.BORN, 0.03) for i in range(60)]
    row = funded_ledger({"low_beta": wins})["rows"]
    low_beta = next(r for r in row if r["key"] == "low_beta")
    assert low_beta["passed"] and low_beta["evidence"] >= low_beta["needed"] and round(low_beta["needed"]) == 800


def test_signal_observations_skip_days_before_birth_and_pay_the_spread():
    db = _memory_db()
    days = [fl.BORN - timedelta(days=3), fl.BORN, fl.BORN + timedelta(days=1)]
    weights = [{"A": 1.0, "B": -1.0}, {"A": 1.0, "B": -1.0}, {"A": 1.0, "C": -1.0}]
    for day, w in zip(days, weights, strict=True):
        db.add(ForwardLabSnapshot(as_of=day, signal="low_beta", weights_json={"efficient": w}))
        db.add(ForwardLabDaily(as_of=day, day=day + timedelta(days=1), signal="low_beta", value_efficient=0.01))
    db.commit()

    got = _funded_observations(db, "nobody")["low_beta"]

    assert [k for k, _, _ in got] == [days[1].isoformat(), days[2].isoformat()]
    # Day one repeats the weights (nothing traded); day two sells B and buys C (2.0 traded at 10 bp).
    assert got[0][2] == 0.01 and abs(got[1][2] - (0.01 - 0.002)) < 1e-12


def test_the_ledger_drops_what_predates_a_candidates_birth():
    early = [("old", fl.BORN - timedelta(days=1), 0.03), ("new", fl.BORN, 0.03)]
    row = next(r for r in funded_ledger({"low_beta": early})["rows"] if r["key"] == "low_beta")
    assert row["observations"] == 1
