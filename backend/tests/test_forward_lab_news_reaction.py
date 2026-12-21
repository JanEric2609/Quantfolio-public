from datetime import UTC, date, datetime, timedelta

import pandas as pd
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.foundation.core.db import Base
from app.foundation.models.entities import NewsWireItem
from app.lab.forward_lab import news_reaction as nr


def _memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


def _panel():
    days = [str(date(2026, 12, 7) + timedelta(days=i)) for i in range(10)]
    px = pd.Series([100, 100, 110, 112, 111, 111, 111, 111, 111, 111], index=days, dtype=float)
    return pd.DataFrame({"AAA": px}), pd.Series(100.0, index=days)


def test_reaction_is_cumulative_excess_from_close_before():
    panel, bench = _panel()
    r = nr.reaction(panel, bench, "AAA", date(2026, 12, 9))  # base = 12-08 close 100
    assert round(r[0], 4) == 0.10 and round(r[1], 4) == 0.12 and round(r[2], 4) == 0.11


def test_incomplete_window_and_unknown_symbol_are_skipped():
    panel, bench = _panel()
    assert nr.reaction(panel, bench, "AAA", date(2026, 12, 15)) is None
    assert nr.reaction(panel, bench, "ZZZ", date(2026, 12, 9)) is None


def test_compute_counts_types_and_ignores_multi_symbol_items():
    panel, bench = _panel()
    db = _memory_db()
    when = datetime(2026, 12, 9, 10, tzinfo=UTC)
    db.add_all([
        NewsWireItem(id="a:1", source="alpaca", published_at=when, received_at=when, headline="x", symbols="AAA", event_type="earnings", direction="up"),
        NewsWireItem(id="a:2", source="alpaca", published_at=when, received_at=when, headline="y", symbols="AAA,BBB", event_type="earnings"),
        NewsWireItem(id="a:3", source="alpaca", published_at=when, received_at=when, headline="z", symbols="AAA", event_type=None),
    ])
    db.commit()
    out = nr.compute(db, panel, bench)
    assert out["items_with_event_type"] == 1 and out["items_complete"] == 1
    assert out["by_event_type"]["earnings"]["n"] == 1 and out["by_event_type"]["earnings"]["enough"] is False


def test_entry_after_open_is_measured_from_that_days_close():
    # US item at 15:00 UTC (session open): base is the 12-09 close (110), so day 0 is 12-10 only.
    day, include = nr.entry("AAA", datetime(2026, 12, 9, 15, tzinfo=UTC))
    panel, bench = _panel()
    r = nr.reaction(panel, bench, "AAA", day, include_day=include)
    assert include is True and round(r[0], 4) == round(112 / 110 - 1, 4)
    # Before the open the same date counts from the previous close.
    day, include = nr.entry("AAA", datetime(2026, 12, 9, 10, tzinfo=UTC))
    assert include is False
    # European listing opens earlier; Asian ones are never pre-open on their UTC date.
    assert nr.entry("SAP.DE", datetime(2026, 12, 9, 8, tzinfo=UTC))[1] is True
    assert nr.entry("SAP.DE", datetime(2026, 12, 9, 6, tzinfo=UTC))[1] is False
    assert nr.entry("7203.T", datetime(2026, 12, 9, 0, 30, tzinfo=UTC))[1] is True


def test_items_stored_long_after_publication_are_backfills_and_do_not_count():
    panel, bench = _panel()
    db = _memory_db()
    when = datetime(2026, 12, 9, 10, tzinfo=UTC)
    db.add_all([
        NewsWireItem(id="a:1", source="alpaca", published_at=when, received_at=when + timedelta(hours=2),
                     headline="live", symbols="AAA", event_type="earnings"),
        NewsWireItem(id="a:2", source="alpaca", published_at=when, received_at=when + timedelta(days=9),
                     headline="late", symbols="AAA", event_type="earnings"),
    ])
    db.commit()
    out = nr.compute(db, panel, bench)
    assert out["items_with_event_type"] == 1 and out["items_backfilled_excluded"] == 1
    assert nr.recorded_in_time(when, None) is False
