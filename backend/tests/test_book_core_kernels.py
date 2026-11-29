from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.foundation import instruments, signals
from app.foundation.core.db import Base


def _memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


def test_instrument_upsert_merges_symbols():
    db = _memory_db()
    key = instruments.key_for(isin="ie00b3xxrp09")
    assert key == "isin:IE00B3XXRP09"
    instruments.upsert(db, key, name="VUSA", symbols={"ibkr": "VUSA"}, proxy_for="sym:SPX", currency="EUR")
    row = instruments.upsert(db, key, symbols={"yahoo": "VUSA.AS"})
    assert instruments.symbol_on(row, "ibkr") == "VUSA" and instruments.symbol_on(row, "yahoo") == "VUSA.AS"
    assert row.name == "VUSA"
    assert [i.key for i in instruments.stand_ins_for(db, "sym:SPX")] == [key]
    with pytest.raises(ValueError):
        instruments.key_for()


def test_signal_emit_is_idempotent_and_validated():
    db = _memory_db()
    a = signals.emit(db, strategy_id="strong_event", instrument_key="sym:SPX", direction="long",
                     conviction=0.8, stop_price=Decimal("4900"), evidence_ref="desk_positions:1")
    b = signals.emit(db, strategy_id="strong_event", instrument_key="sym:SPX", direction="long",
                     evidence_ref="desk_positions:1")
    assert a.id == b.id
    assert len(signals.recent(db, strategy_id="strong_event")) == 1
    with pytest.raises(ValueError):
        signals.emit(db, strategy_id="x", instrument_key="sym:SPX", direction="up")
    with pytest.raises(ValueError):
        signals.emit(db, strategy_id="x", instrument_key="sym:SPX", direction="long", conviction=2)
