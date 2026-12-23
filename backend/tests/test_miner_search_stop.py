"""L-E8: the factor miner stops proposing once luck alone reaches its best result."""
import numpy as np
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.foundation import quant_metrics as qm
from app.foundation.core.db import Base
from app.foundation.models.entities import FactorsLibrary
from app.lab.alphacrafter import search_stopped


def _memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


def _trials(db, means: list[float], *, stored_stats: bool = True) -> None:
    rng = np.random.default_rng(1)
    for i, mean in enumerate(means):
        series = rng.normal(0.0, 0.1, 252)
        series = series - series.mean() + mean * 0.1
        meta = {"series": series.tolist()}
        if stored_stats:
            meta |= {"icir": float(series.mean() / series.std(ddof=1)), "n_obs": 252}
        qm.record_trial(db, qm.ALPHACRAFTER_MINER_FAMILY, f"t{i}", meta, config_hash=f"t{i}")
    db.commit()


def test_open_without_trials():
    assert search_stopped(_memory_db()) is None


def test_open_while_one_trial_clears_the_bar():
    db = _memory_db()
    _trials(db, [0.0, 0.0, 0.5])
    assert search_stopped(db) is None


def test_stops_when_no_trial_clears_the_bar():
    for stored_stats in (True, False):
        db = _memory_db()
        _trials(db, [0.0] * 29 + [0.05], stored_stats=stored_stats)
        reason = search_stopped(db)
        assert reason is not None and "30 ideas" in reason


def test_open_while_a_factor_is_admitted():
    db = _memory_db()
    _trials(db, [0.0] * 30)
    db.add(FactorsLibrary(name="momentum", formula_json="{}", source="quant_factors", ic_summary_json="{}"))
    db.commit()
    assert search_stopped(db) is None
