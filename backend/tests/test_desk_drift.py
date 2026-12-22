"""L-E12: a long position's share of the market's usual rise is not evidence of an edge."""
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

from app.decision.desk.scoring import DRIFT_PER_YEAR, _trade, score_cell


def _position(direction: str, days: float = 365.25):
    start = datetime(2026, 1, 5, tzinfo=UTC)
    return SimpleNamespace(
        units=10, quantity=None, net_eur=Decimal("70"), entry_at=start.replace(tzinfo=None),
        exit_at=start + timedelta(days=days), entry_price=Decimal("100"), spread_pct=None, entry_fee=None, exit_fee=None,
        leverage_or_omega=Decimal("1"), underlying_move=None, direction=direction, would_take_live=False, liquid=True,
    )


def test_a_long_that_only_rode_the_market_has_nothing_left():
    long = _trade(_position("long"))
    assert long.drift == 1000 * DRIFT_PER_YEAR
    assert score_cell([long])["mean_ex_drift"] == 0.0
    assert score_cell([_trade(_position("short"))])["mean_ex_drift"] == 140.0
    assert score_cell([])["mean_ex_drift"] is None
