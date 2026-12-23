from datetime import UTC, date, datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.decision.desk import costline
from app.foundation.core.db import Base
from app.foundation.estr import store_fixings


def _memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


def test_knockout_break_even_adds_financing_per_night():
    db = _memory_db()
    assert costline.financing_rate(db) == 0.05  # no fixing stored: 2 % + 3 % margin
    store_fixings(db, [{"date": date(2026, 12, 1), "value": 1.9}])
    db.commit()
    rate = costline.financing_rate(db)
    line = costline.product_line(db, "knockout", 10, 0.01, 1.98, 198, 5)
    assert line and f"{(0.02 / 10) + 0.9 * rate / 365 * 5:.2%}" in line and "margin assumed" in line


def test_warrant_and_cfd_lines_and_missing_leverage():
    db = _memory_db()
    warrant = costline.product_line(db, "warrant", 5, 0.02, 2, 200, 3)
    assert warrant and "0.60%" in warrant and "time decay" in warrant
    assert costline.product_line(db, "knockout", None, 0.01, 2, 200, 1) is None
    assert "0.45%" in costline.cfd_line(15, 0.001, 3)
    assert costline.nights(datetime(2026, 12, 1, 22, tzinfo=UTC), datetime(2026, 12, 3, 9, tzinfo=UTC)) == 2
    assert costline.nights(datetime(2026, 12, 1, tzinfo=UTC), None) == 0
