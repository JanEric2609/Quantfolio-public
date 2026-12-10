import json

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.foundation import research_facts as rf
from app.foundation import sector_medians as sm
from app.foundation.core.db import Base
from app.foundation.models.entities import Fundamental


def _memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


def _seed(db, n, sector="Tech", industry="Software", pe=20.0):
    for i in range(n):
        db.add(Fundamental(ticker=f"T{sector}{i}", data_json=json.dumps(
            {"sector": sector, "industry": industry, "pe_ratio": pe + i, "forward_pe": -5.0})))
    db.commit()


def test_median_needs_enough_peers_and_ignores_negative_multiples():
    sm.clear_cache()
    db = _memory_db()
    _seed(db, 5)
    assert sm.peer_medians(db, "X", "Tech", "Software") == {}
    sm.clear_cache()
    db.query(Fundamental).delete()
    _seed(db, 9)
    out = sm.peer_medians(db, "X", "Tech", "Software")
    assert out["pe_ratio"].n == 9 and out["pe_ratio"].median == 24.0
    assert out["pe_ratio"].group == "industry"
    assert "forward_pe" not in out  # negative values are not peers


def test_company_is_left_out_of_its_own_median():
    sm.clear_cache()
    db = _memory_db()
    _seed(db, 9)
    own = "TTech0"
    with_self = sm.peer_medians(db, "other", "Tech", "Software")["pe_ratio"]
    sm.clear_cache()
    without = sm.peer_medians(db, own, "Tech", "Software")["pe_ratio"]
    assert with_self.n == 9 and without.n == 8


def test_versus_band():
    pm = sm.PeerMedian(20.0, 10, "sector", "Tech")
    assert sm.versus(30.0, pm) == "above"
    assert sm.versus(10.0, pm) == "below"
    assert sm.versus(21.0, pm) == "in line"


def test_fundamental_view_judges_against_median_and_grammar():
    pm = sm.PeerMedian(20.0, 12, "industry", "Software")
    ctx = {"fundamentals": {"pe_ratio": 30.0, "revenue_growth": 0.04, "earnings_growth": 0.01, "period_months": 3},
           "peer_medians": {"pe_ratio": pm}}
    text = rf.fundamentals_text(rf.build_fact_table(ctx))
    assert "above the industry median of 20.0 (Software, 12 peers" in text
    assert "Revenue is " in text and "Earnings are " in text


def test_no_peers_says_so():
    ctx = {"fundamentals": {"pe_ratio": 30.0}}
    text = rf.fundamentals_text(rf.build_fact_table(ctx))
    assert "too few sector peers" in text
