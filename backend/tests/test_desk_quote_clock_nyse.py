"""A US underlying's quote-lost clock runs on NYSE hours, not on the desk's 08:00 window."""
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace

from app.decision.desk import calendar as cal
from app.decision.desk import service
from app.decision.desk.guard import check_exit


def _berlin(h, m):
    return datetime(2026, 11, 18, h, m, tzinfo=cal.BERLIN)


def _pos(isin):
    last_night = datetime(2026, 11, 17, 21, 44, tzinfo=cal.BERLIN).astimezone(UTC)
    return SimpleNamespace(stop_price=None, max_exit_at=None, last_quote_at=last_night, entry_at=last_night,
                           underlying_isin=isin)


def test_the_clock_floor_is_none_while_nyse_is_closed_and_starts_at_its_open():
    assert cal.quote_clock_floor("US0378331005", _berlin(9, 0)) is None
    assert cal.quote_clock_floor("US0378331005", _berlin(15, 35)) == _berlin(15, 30)
    assert cal.quote_clock_floor("DE0007164600", _berlin(9, 0)) == _berlin(8, 5)


def test_a_us_position_is_not_quote_lost_before_nyse_has_been_open_ten_minutes():
    pos = _pos("US0378331005")
    assert check_exit(pos, None, _berlin(8, 30)) is None  # a German name would be lost here
    assert check_exit(_pos("DE0007164600"), None, _berlin(8, 30)) == "quote_lost"
    assert check_exit(pos, None, _berlin(15, 35)) is None
    assert check_exit(pos, None, _berlin(15, 41)) == "quote_lost"


def test_waiting_for_a_price_does_not_count_closed_nyse_hours():
    pos = _pos("US0378331005")
    assert service._quote_missing_for(pos, _berlin(9, 0)) == 0.0
    assert service._quote_missing_for(pos, _berlin(15, 40)) == Decimal("600")


def test_the_control_center_floor_matches_the_desks_for_a_us_position():
    from app.foundation.control_center import _quote_clock_floor

    now = _berlin(15, 35).astimezone(UTC)
    start = _berlin(8, 5)
    assert _quote_clock_floor(SimpleNamespace(underlying_isin="US0378331005"), start, now) == _berlin(15, 30)
    assert _quote_clock_floor(SimpleNamespace(underlying_isin="DE0007164600"), start, now) == start
