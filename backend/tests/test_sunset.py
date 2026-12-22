"""Every paper test has a review date and a stop condition (roadmap L-E4)."""
from datetime import date

from app.decision.desk import prereg, prereg_events
from app.lab.algo_lab import calendar_rows
from app.lab.algo_lab.sunset import CALENDAR
from app.lab.forward_lab.signals import SIGNAL_NAMES


def test_every_desk_cell_and_signal_has_an_end_date():
    keys = {s.key for s in CALENDAR}
    assert len(keys) == len(CALENDAR)
    assert set(prereg.CELLS) | set(prereg_events.EVENT_CELLS) | set(SIGNAL_NAMES) <= keys
    assert all(s.stop_if for s in CALENDAR)


def test_rows_are_sorted_with_days_left():
    rows = calendar_rows(date(2027, 3, 19))
    assert [r["review_by"] for r in rows] == sorted(r["review_by"] for r in rows)
    assert rows[0]["days_left"] == 1
