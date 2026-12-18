"""The instrument master table (roadmap C1, step 1): additive, guarded, reversible, filled from the registry.

Nothing reads the table yet, so these tests also pin that filling it changes no number anywhere.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import sqlalchemy as sa
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.foundation import instruments
from app.foundation.core.db import Base
from app.foundation.instrument_lookup import lookup
from app.foundation.models.entities import Asset, BrokerInstrument, Instrument

BACKEND = Path(__file__).resolve().parent.parent
ISIN_A = "IE0000000001"
ISIN_B = "US0000000002"


def _memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


def _alembic(url: str, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "DATABASE_URL": url}
    return subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND, env=env, capture_output=True,
                          text=True, timeout=600)


def test_migration_matches_the_model_and_the_downgrade_works():
    url = f"sqlite:///{os.path.join(tempfile.mkdtemp(), 'm.db')}"
    up = _alembic(url, "upgrade", "head")
    assert up.returncode == 0, up.stderr[-2000:]
    insp = sa.inspect(create_engine(url))
    assert insp.has_table("instruments")
    cols = {c["name"]: c for c in insp.get_columns("instruments")}
    model = Instrument.__table__.columns
    assert set(cols) == {c.name for c in model}
    for c in model:
        assert cols[c.name]["nullable"] == c.nullable, c.name
        length = getattr(c.type, "length", None)
        if length:
            assert cols[c.name]["type"].length == length, c.name
    unique = {i["name"]: i["unique"] for i in insp.get_indexes("instruments")}
    assert unique == {"ix_instruments_key": 1, "ix_instruments_isin": 1}

    down = _alembic(url, "downgrade", "0171_user_preferences")
    assert down.returncode == 0, down.stderr[-2000:]
    assert not sa.inspect(create_engine(url)).has_table("instruments")
    again = _alembic(url, "upgrade", "head")
    assert again.returncode == 0, again.stderr[-2000:]
    assert sa.inspect(create_engine(url)).has_table("instruments")


def test_migration_is_a_no_op_when_the_table_already_exists():
    url = f"sqlite:///{os.path.join(tempfile.mkdtemp(), 'g.db')}"
    assert _alembic(url, "upgrade", "0171_user_preferences").returncode == 0
    engine = create_engine(url)
    Instrument.__table__.create(engine)  # a deployment that already has it (the private tree creates it earlier)
    with engine.begin() as conn:
        conn.execute(sa.text("INSERT INTO instruments (id, key, asset_class, symbols_json, created_at, updated_at) "
                             "VALUES ('1', 'sym:X', 'etf', '{}', '2026-01-01', '2026-01-01')"))
    up = _alembic(url, "upgrade", "head")
    assert up.returncode == 0, up.stderr[-2000:]
    with engine.connect() as conn:
        assert conn.execute(sa.text("SELECT count(*) FROM instruments")).scalar() == 1  # rows untouched


def test_upsert_merges_symbols_and_keeps_given_fields():
    db = _memory_db()
    key = instruments.key_for(isin=ISIN_A.lower())
    assert key == f"isin:{ISIN_A}"
    instruments.upsert(db, key, name="Fund A", symbols={"t212": "FNDAd_EQ"}, currency="EUR")
    row = instruments.upsert(db, key, symbols={"yahoo": "FNDA.DE"})
    assert instruments.symbol_on(row, "t212") == "FNDAd_EQ" and instruments.symbol_on(row, "yahoo") == "FNDA.DE"
    assert row.name == "Fund A" and row.currency == "EUR"


def _seed(db):
    db.add_all([
        Asset(isin=ISIN_A, symbol="FNDA.DE", exchange="XETRA", name="Fund A", asset_type="etf", currency="EUR"),
        Asset(isin=ISIN_A, symbol="FNDA.L", exchange="LSE", name="Fund A", asset_type="etf", currency="USD"),
        Asset(isin=ISIN_B, symbol="SHRB", name="Share B", asset_type="stock", currency="USD"),
        Asset(isin=None, symbol="IDX1", name="Index One", asset_type="etf", currency="EUR"),
        Asset(isin=None, symbol=None, name="Nameless"),
    ])
    db.add(BrokerInstrument(source="trading212", ticker="FNDAd_EQ", isin=ISIN_A, currency="EUR",
                            synced_at=datetime.now(UTC)))
    db.commit()


def test_backfill_one_instrument_per_isin_and_is_idempotent():
    db = _memory_db()
    _seed(db)
    assert instruments.backfill_from_registry(db) == 3
    db.commit()
    rows = {r.key: r for r in db.query(Instrument).all()}
    assert set(rows) == {f"isin:{ISIN_A}", f"isin:{ISIN_B}", "sym:IDX1"}
    fund = rows[f"isin:{ISIN_A}"]
    assert (fund.name, fund.asset_class, fund.currency) == ("Fund A", "etf", "EUR")  # the EUR listing is picked
    assert instruments.symbol_on(fund, "yahoo") == "FNDA.DE" and instruments.symbol_on(fund, "t212") == "FNDAd_EQ"
    assert rows["sym:IDX1"].isin is None
    snapshot = {r.key: (r.name, r.asset_class, r.currency, r.symbols_json, r.updated_at) for r in rows.values()}
    assert instruments.backfill_from_registry(db) == 3
    db.commit()
    again = {r.key: (r.name, r.asset_class, r.currency, r.symbols_json, r.updated_at) for r in db.query(Instrument)}
    assert again == snapshot


def test_backfill_agrees_with_the_facts_lookup_and_touches_nothing_else():
    db = _memory_db()
    _seed(db)
    before = {
        "assets": sorted(((a.isin, a.symbol, a.name, a.asset_type, a.currency) for a in db.query(Asset)), key=str),
        "t212": db.query(BrokerInstrument).count(),
    }
    instruments.backfill_from_registry(db)
    db.commit()
    for isin, ticker in [(ISIN_A, "FNDA.DE"), (ISIN_B, "SHRB")]:
        facts = lookup(db, ticker, isin)
        row = db.query(Instrument).filter(Instrument.key == f"isin:{isin}").one()
        assert row.name == facts.name and row.isin == facts.isin
        assert row.asset_class == facts.asset_type
    assert before == {
        "assets": sorted(((a.isin, a.symbol, a.name, a.asset_type, a.currency) for a in db.query(Asset)), key=str),
        "t212": db.query(BrokerInstrument).count(),
    }


def test_long_registry_values_are_cut_to_the_column_sizes():
    db = _memory_db()
    db.add(Asset(isin=ISIN_B, symbol="SHRB", name="N" * 200, asset_type="a_very_long_asset_type", currency="EUR"))
    db.commit()
    instruments.backfill_from_registry(db)
    row = db.query(Instrument).one()
    assert len(row.name or "") == 120 and len(row.asset_class) == 16


def test_filling_the_table_changes_no_book_number():
    """The paper books list reads the same before and after the backfill."""
    from desk_helpers import make_user
    from fastapi.testclient import TestClient

    from app.foundation.auth import current_user
    from app.foundation.core.db import get_db
    from app.main import app

    db = _memory_db()
    admin = make_user(db, "admin", "owner")
    _seed(db)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[current_user] = lambda: admin
    try:
        client = TestClient(app)
        before = client.get("/api/books").json()
        paper_before = client.get("/api/paper-portfolio/").json()
        instruments.backfill_from_registry(db)
        db.commit()
        assert client.get("/api/books").json() == before
        assert client.get("/api/paper-portfolio/").json() == paper_before
    finally:
        app.dependency_overrides.clear()


def test_backfill_script_is_a_dry_run_unless_applied(monkeypatch):
    import importlib.util

    db = _memory_db()
    _seed(db)
    spec = importlib.util.spec_from_file_location("backfill_instruments", BACKEND / "scripts" / "backfill_instruments.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod, "SessionLocal", lambda: db)
    monkeypatch.setattr(db, "close", lambda: None)
    calls: list[str] = []
    monkeypatch.setattr(db, "commit", lambda: calls.append("commit"))
    monkeypatch.setattr(db, "rollback", lambda: calls.append("rollback"))
    monkeypatch.setattr(sys, "argv", ["backfill_instruments.py"])
    mod.main()
    assert calls == ["rollback"]  # a dry run never commits
    calls.clear()
    monkeypatch.setattr(sys, "argv", ["backfill_instruments.py", "--apply"])
    mod.main()
    assert calls == ["commit"]
    assert db.query(Instrument).count() == 3


def test_backfill_respects_what_is_already_in_the_table():
    db = _memory_db()
    _seed(db)
    # an instrument that already carries the ISIN under a symbol key, with a hand-set class and name
    db.add(Instrument(key="sym:FNDA.DE", isin=ISIN_A, name="Hand name", asset_class="index", symbols_json="{}"))
    db.commit()
    instruments.backfill_from_registry(db)  # must not hit the unique ISIN index
    db.commit()
    rows = {r.key: r for r in db.query(Instrument)}
    assert f"isin:{ISIN_A}" not in rows
    held = rows["sym:FNDA.DE"]
    assert (held.name, held.asset_class, held.isin) == ("Hand name", "index", ISIN_A)  # not overwritten
    assert held.currency == "EUR"  # a blank is filled
    assert instruments.symbol_on(held, "t212") == "FNDAd_EQ"  # symbols merge in


def test_backfill_gives_one_instrument_to_a_security_listed_with_and_without_isin():
    db = _memory_db()
    _seed(db)
    db.add(Asset(isin=None, symbol="FNDA.DE", name="Fund A (manual)", asset_type="etf", currency="EUR"))
    db.commit()
    instruments.backfill_from_registry(db)
    keys = {r.key for r in db.query(Instrument)}
    assert "sym:FNDA.DE" not in keys and f"isin:{ISIN_A}" in keys


def test_backfill_finds_a_registry_isin_stored_in_lower_case_and_types_a_blank_class():
    db = _memory_db()
    db.add(Asset(isin=ISIN_B.lower(), symbol="SHRB", name="Share B", asset_type="", currency="USD"))
    db.commit()
    assert instruments.backfill_from_registry(db) == 1
    row = db.query(Instrument).one()
    assert row.key == f"isin:{ISIN_B}" and row.asset_class == "unknown"  # not guessed to be an ETF


def test_backfill_script_explains_a_missing_table(monkeypatch, capsys):
    import importlib.util

    import pytest

    engine = create_engine("sqlite:///:memory:", poolclass=StaticPool, connect_args={"check_same_thread": False})
    db = sessionmaker(bind=engine)()  # no tables at all
    spec = importlib.util.spec_from_file_location("backfill_instruments", BACKEND / "scripts" / "backfill_instruments.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod, "SessionLocal", lambda: db)
    monkeypatch.setattr(sys, "argv", ["backfill_instruments.py"])
    with pytest.raises(SystemExit) as exc:
        mod.main()
    assert exc.value.code == 1 and "alembic upgrade head" in capsys.readouterr().out


def _facts_without_master(f):
    from dataclasses import replace

    return replace(f, instrument_key=None, venue_symbols={})


def test_lookup_reports_the_table_row_and_changes_no_other_fact():
    db = _memory_db()
    _seed(db)
    before = lookup(db, "FNDA.DE", ISIN_A)
    assert before.instrument_key is None and before.venue_symbols == {}
    instruments.backfill_from_registry(db)
    db.commit()
    after = lookup(db, "FNDA.DE", ISIN_A)
    assert after.instrument_key == f"isin:{ISIN_A}"
    assert after.venue_symbols == {"yahoo": "FNDA.DE", "t212": "FNDAd_EQ"}
    assert _facts_without_master(after) == before  # every other answer is exactly what it was
    idx = lookup(db, "IDX1")
    assert idx.instrument_key == "sym:IDX1" and idx.isin is None
    assert lookup(db, "NOPE").instrument_key is None


def test_lookup_still_works_when_the_table_is_missing_and_picks_it_up_once_it_exists():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine, tables=[t for t in Base.metadata.sorted_tables if t.name != "instruments"])
    db = sessionmaker(bind=engine, autoflush=False, autocommit=False)()
    _seed(db)
    got = lookup(db, "FNDA.DE", ISIN_A)
    assert got.name == "Fund A" and got.instrument_key is None and got.venue_symbols == {}
    assert db.query(Asset).count() == 5  # the same session is still usable
    Instrument.__table__.create(engine)  # the migration arrives
    instruments.backfill_from_registry(db)
    db.commit()
    assert lookup(db, "FNDA.DE", ISIN_A).instrument_key == f"isin:{ISIN_A}"


def test_lookup_is_a_read_it_never_flushes_the_callers_pending_rows():
    db = _memory_db()
    _seed(db)
    db.add(Instrument(key="sym:PENDING", asset_class="etf", symbols_json="{}"))  # added, not flushed
    assert lookup(db, "FNDA.DE", ISIN_A).name == "Fund A"
    assert len(db.new) == 1


def test_damaged_symbols_json_reads_as_empty():
    row = Instrument(key="isin:" + ISIN_A, asset_class="etf", symbols_json="{not json")
    assert instruments.venue_symbols(row) == {}
    assert instruments.venue_symbols(Instrument(key="k", asset_class="etf", symbols_json="[1]")) == {}
    assert instruments.venue_symbols(None) == {}
    assert instruments.venue_symbols(Instrument(key="k", asset_class="etf", symbols_json='{"yahoo": "X"}')) == {
        "yahoo": "X"}


def test_upsert_with_an_isin_held_under_another_key_refreshes_that_instrument():
    db = _memory_db()
    instruments.upsert(db, "isin:" + ISIN_A, isin=ISIN_A, name="Held")
    row = instruments.upsert(db, "sym:FNDA.DE", isin=ISIN_A, symbols={"yahoo": "FNDA.DE"})  # no IntegrityError
    assert row.key == "isin:" + ISIN_A and instruments.symbol_on(row, "yahoo") == "FNDA.DE"
    assert db.query(Instrument).count() == 1


def test_upsert_survives_losing_a_race_on_the_key():
    db = _memory_db()
    instruments.upsert(db, "isin:" + ISIN_A, name="Winner")
    db.commit()
    real = db.scalar
    calls = {"n": 0}

    def blind_first_read(*a, **k):
        calls["n"] += 1
        return None if calls["n"] == 1 else real(*a, **k)

    db.scalar = blind_first_read  # type: ignore[method-assign]
    row = instruments.upsert(db, "isin:" + ISIN_A, name="Loser", symbols={"yahoo": "X"})
    db.scalar = real  # type: ignore[method-assign]
    assert row.name == "Loser" and instruments.symbol_on(row, "yahoo") == "X"  # the winner's row was reused
    assert db.query(Instrument).count() == 1


def test_the_table_check_does_not_roll_back_what_the_caller_flushed():
    """On a single-connection pool a second connection's release rolled the caller's open transaction back."""
    db = _memory_db()
    db.add(Asset(isin=ISIN_B, symbol="SHRB", name="Share B", asset_type="stock", currency="USD"))
    db.flush()  # in the open transaction, not committed
    assert lookup(db, "SHRB", ISIN_B).in_registry
    db.commit()
    assert db.query(Asset).filter(Asset.symbol == "SHRB").count() == 1
