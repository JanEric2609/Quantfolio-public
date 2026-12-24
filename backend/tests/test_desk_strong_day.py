"""The strong-day cell (ADR 0028 amendment 2026-12-01): rule reading, candidates, exits, registration, replay parity."""
import importlib.util
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.decision.desk import cfd_instruments as ci
from app.decision.desk import events, prereg_events, strong_day
from app.decision.desk.cell_names import cell_name
from app.foundation import technical
from app.foundation.core.db import Base
from app.foundation.models.entities import DeskPosition

NY = ZoneInfo("America/New_York")
TODAY = date(2026, 12, 1)  # a Tuesday
NOW = datetime(2026, 12, 1, 11, 10, tzinfo=NY).astimezone(UTC)


def _memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


def _day(d, closes):
    t0 = datetime(d.year, d.month, d.day, 9, 30, tzinfo=NY)
    return [{"t": (t0 + timedelta(minutes=30 * i)).astimezone(UTC), "c": c} for i, c in enumerate(closes)]


def _history(n=24):
    bars, level, d = [], 100.0, TODAY - timedelta(days=40)
    for i in range(n):
        while d.weekday() > 4:
            d += timedelta(days=1)
        level *= 1.01 if i % 2 else 0.99
        bars += _day(d, [level] * 13)
        d += timedelta(days=1)
    return bars, level


def _today(level, decide, confirm, tail=0.0):
    return _day(TODAY, [level, level * (1 + decide), level * (1 + confirm)] + [level * (1 + tail)] * 10)


def test_strong_up_day_is_read_long():
    bars, level = _history()
    reading = strong_day.read_day(bars + _today(level, 0.02, 0.02), TODAY)
    assert reading and reading["sign"] == 1 and reading["r"] > 0.019 and reading["prev_close"] == level


def test_strong_down_day_is_read_short():
    bars, level = _history()
    reading = strong_day.read_day(bars + _today(level, -0.02, -0.02), TODAY)
    assert reading and reading["sign"] == -1


def test_small_move_giveback_and_short_history_give_nothing():
    bars, level = _history()
    assert strong_day.read_day(bars + _today(level, 0.002, 0.002), TODAY) is None   # under one sigma
    assert strong_day.read_day(bars + _today(level, 0.02, 0.012), TODAY) is None    # gave back more than a quarter
    short, lv = _history(10)
    assert strong_day.read_day(short + _today(lv, 0.02, 0.02), TODAY) is None       # not enough sessions


def test_unconfirmed_day_without_the_1030_bar_gives_nothing():
    bars, level = _history()
    today = _today(level, 0.02, 0.02)[:2]
    assert strong_day.read_day(bars + today, TODAY) is None


def test_entry_window_is_after_the_confirming_bar_and_flat_time():
    assert strong_day.in_entry_window(NOW)
    assert not strong_day.in_entry_window(datetime(2026, 12, 1, 10, 45, tzinfo=NY).astimezone(UTC))
    assert not strong_day.in_entry_window(datetime(2026, 12, 1, 11, 45, tzinfo=NY).astimezone(UTC))
    assert not strong_day.in_entry_window(datetime(2026, 12, 5, 11, 10, tzinfo=NY).astimezone(UTC))  # Saturday
    assert strong_day.flat_at(NOW) == datetime(2026, 12, 1, 15, 57, tzinfo=NY).astimezone(UTC)


class _Provider:
    def __init__(self, bars):
        self.bars = bars

    def get_intraday_bars(self, symbol, timeframe, start, end):
        assert timeframe == "30Min"
        return self.bars


def _patch(monkeypatch):
    monkeypatch.setattr(ci, "reference_price", lambda db, cli, inst, now, errors=None: Decimal("680"))
    monkeypatch.setattr(ci, "daily_bars", lambda db, inst, days=400: [technical.Bar(TODAY, 6800, 6900, 6700, 6850)])


def test_candidates_for_both_us_indices_with_a_stop_in_index_points(monkeypatch):
    db = _memory_db()
    _patch(monkeypatch)
    bars, level = _history()
    out = strong_day.prepare(db, _Provider(bars + _today(level, -0.02, -0.02)), None, NOW)
    assert {c.inst.key for c in out} == {"SPX", "NDX"} and all(c.cell == "strong_day:cfd" for c in out)
    c = out[0]
    assert c.direction == "short" and c.max_exit_at == strong_day.flat_at(NOW) and c.level == Decimal("6850")
    assert Decimal("0") < c.stop_distance < Decimal("6850") * Decimal("0.02") and "strong day" in c.reason
    assert strong_day.prepare(db, None, None, NOW) == []                              # no Alpaca key
    assert strong_day.prepare(db, _Provider(bars + _today(level, 0.02, 0.02)), None,
                              datetime(2026, 12, 1, 14, 0, tzinfo=NY).astimezone(UTC)) == []  # outside the window


def test_one_entry_per_index_per_day(monkeypatch):
    db = _memory_db()
    _patch(monkeypatch)
    bars, level = _history()
    spx = ci.by_key("SPX").underlying
    db.add(DeskPosition(id="p1", user_id="u", mode="paper", cell="strong_day:cfd", signal="x", product_type="cfd", isin="x",
                        underlying_isin=spx.isin, direction="long", created_at=NOW))
    db.commit()
    out = strong_day.prepare(db, _Provider(bars + _today(level, 0.02, 0.02)), None, NOW)
    assert {c.inst.key for c in out} == {"NDX"}


def _position(db, direction="long", entry="100", initial_stop="99"):
    from app.decision.desk.ledger import append_event
    p = DeskPosition(user_id="u", mode="paper", cell="strong_day:cfd", signal="strong_day", product_type="cfd", isin="X",
                     underlying_isin="I", direction=direction, entry_price=Decimal(entry), stop_price=Decimal(initial_stop),
                     status="open")
    db.add(p)
    db.flush()
    append_event(db, "fill", "paper", {"stop": initial_stop}, p.id, now=NOW)
    return p


def test_trailing_stop_and_no_target_for_strong_day():
    db = _memory_db()
    p = _position(db)  # risk 1: trail one risk behind the best price once 1 in profit, no target
    assert events._strong_exit(db, p, Decimal("103")) is None                  # far past 2R: this cell has no target
    assert p.stop_price == Decimal("102.0000")                                  # trailed one risk behind the best price
    assert events._strong_exit(db, p, Decimal("101")) is None and p.stop_price == Decimal("102.0000")  # never loosens
    s = _position(db, "short", entry="100", initial_stop="101")
    assert events._strong_exit(db, s, Decimal("97")) is None and s.stop_price == Decimal("98.0000")
    assert "strong_day:cfd" in events.TRAILING_CELLS


def test_cell_is_registered_named_and_pinned():
    assert "strong_day:cfd" in prereg_events.EVENT_CELLS and len(prereg_events.EVENT_CELLS) == 8
    assert cell_name("strong_day:cfd") == "strong day"
    assert prereg_events.EVENT_SPEC["rules"]["strong_day"]["stop_sigma"] == 0.3


def test_matches_the_replay_script_on_the_same_bars():
    spec = importlib.util.spec_from_file_location(
        "strong_day_replay", Path(__file__).resolve().parents[1] / "scripts" / "strong_day_replay.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for decide, confirm in ((0.02, 0.02), (-0.02, -0.02), (0.02, 0.012), (0.002, 0.002)):
        bars, level = _history()
        all_bars = bars + _today(level, decide, confirm)
        replay = mod.run([{"t": b["t"], "c": b["c"]} for b in all_bars], 3.0)
        live = strong_day.read_day(all_bars, TODAY)
        fired = [x for x in replay["primary"] if x[0] == TODAY]
        assert bool(live) == bool(fired)
        if live:
            assert fired[0][1] == live["sign"]




def _closed(db, *, direction="long", entry_at=NOW, net="1.00", pid="c1"):
    db.add(DeskPosition(
        id=pid, user_id="u", mode="paper", cell="strong_day:cfd", signal="strong_day", product_type="cfd",
        isin=ci.by_key("SPX").underlying.isin, underlying_isin=ci.by_key("SPX").underlying.isin, direction=direction,
        status="closed", entry_price=Decimal("100"), quantity=Decimal("10"), spread_pct=Decimal("0.001"),
        entry_at=entry_at, net_eur=Decimal(net), prereg_hash=prereg_events.EVENT_HASH))
    db.commit()


class _CloseProvider:
    def __init__(self, close):
        self.close, self.calls = close, 0

    def get_intraday_bars(self, symbol, timeframe, start, end):
        self.calls += 1
        day = start.astimezone(NY).date()
        return [] if self.close is None else [{"t": datetime(day.year, day.month, day.day, 15, 30, tzinfo=NY), "c": self.close}]


def test_plain_baseline_holds_the_same_entry_to_the_close_with_the_same_costs(monkeypatch):
    db = _memory_db()
    _closed(db)
    provider = _CloseProvider(101.0)
    monkeypatch.setattr(strong_day.news, "alpaca_for", lambda _db: provider)
    strong_day._CLOSES.clear()
    later = NOW + timedelta(days=1)

    out = strong_day.plain_baseline(db, later)
    again = strong_day.plain_baseline(db, later)

    # +1 % on 1000 = 10 gross, less 1.00 spread and 0.05 FX fee.
    assert out == again == {"n": 1, "n_closed": 1, "rule_mean_eur": 1.0, "plain_mean_eur": 8.95}
    assert provider.calls == 1


def test_plain_baseline_waits_for_the_close_and_skips_what_it_cannot_read(monkeypatch):
    db = _memory_db()
    assert strong_day.plain_baseline(db, NOW)["n_closed"] == 0
    _closed(db)
    strong_day._CLOSES.clear()
    strong_day._MISSES.clear()
    monkeypatch.setattr(strong_day.news, "alpaca_for", lambda _db: _CloseProvider(101.0))
    assert strong_day.plain_baseline(db, NOW)["n"] == 0  # the session is still open
    monkeypatch.setattr(strong_day.news, "alpaca_for", lambda _db: _CloseProvider(None))
    assert strong_day.plain_baseline(db, NOW + timedelta(days=1))["n"] == 0
    back = _CloseProvider(101.0)
    monkeypatch.setattr(strong_day.news, "alpaca_for", lambda _db: back)
    assert strong_day.plain_baseline(db, NOW + timedelta(days=1, minutes=5))["n"] == 0 and back.calls == 0
    assert strong_day.plain_baseline(db, NOW + timedelta(days=1, hours=2))["n"] == 1
    monkeypatch.setattr(strong_day.news, "alpaca_for", lambda _db: None)
    assert strong_day.plain_baseline(db, NOW + timedelta(days=1))["n"] == 0
