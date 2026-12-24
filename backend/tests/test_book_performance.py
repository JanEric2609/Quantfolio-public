"""Time-weighted unit value of the real book: flows are never return."""
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.foundation import book_performance
from app.foundation.core.db import Base
from app.foundation.models.entities import BookPositionSnapshot, User


def _memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


D0 = date.today() - timedelta(days=10)


def _day(i: int) -> str:
    return (D0 + timedelta(days=i)).isoformat()


def _snap(db, user, i, qty, source="dkb", price=None):
    db.add(BookPositionSnapshot(
        user_id=user.id, snapshot_date=D0 + timedelta(days=i), source=source, account_id="a1",
        isin="IE00B4L5Y983", ticker="EUNL.DE", name="MSCI World", quantity=Decimal(str(qty)), currency="EUR",
        current_price=price,
    ))


def _run(db, user, prices, bench=None):
    def closes(_db, symbol, days=730, **kw):
        return bench if symbol == "BENCH" else prices
    with patch("app.foundation.eur_prices.eur_closes", side_effect=closes):
        return book_performance.compute_book_performance(db, user.id, benchmark="BENCH")


def test_a_savings_plan_purchase_is_a_flow_not_return():
    db = _memory_db()
    user = User(username="u", password_hash="x")
    db.add(user)
    db.commit()
    # 10 units, price 100 -> 110 -> 110; on day 2 ten more units are bought.
    _snap(db, user, 0, 10)
    _snap(db, user, 2, 20)
    db.commit()
    prices = {_day(0): 100.0, _day(1): 110.0, _day(2): 110.0}
    perf = _run(db, user, prices, bench={_day(0): 50.0, _day(1): 55.0, _day(2): 55.0})
    assert perf["available"]
    assert perf["twr"] == pytest.approx(0.10)  # only the 100 -> 110 move
    assert perf["value_end_eur"] == pytest.approx(2200.0)
    assert perf["net_contributions_eur"] == pytest.approx(1100.0)
    assert perf["benchmark_return"] == pytest.approx(0.10)
    # Naive value growth would read 2200 / 1000 - 1 = 120 %.
    assert perf["series"][-1]["net_flow"] == pytest.approx(1100.0)


def test_irr_matches_the_flows():
    flows = [(date(2025, 1, 1), -1000.0), (date(2026, 1, 1), 1100.0)]
    assert book_performance.xirr(flows) == pytest.approx(0.10, abs=1e-9)
    assert book_performance.xirr([(date(2025, 1, 1), -1.0)]) is None


def test_no_snapshots_is_unavailable():
    db = _memory_db()
    user = User(username="u", password_hash="x")
    db.add(user)
    db.commit()
    perf = book_performance.compute_book_performance(db, user.id)
    assert perf["available"] is False and "snapshot" in perf["reason"]


def test_two_brokers_sum_per_isin():
    db = _memory_db()
    user = User(username="u", password_hash="x")
    db.add(user)
    db.commit()
    _snap(db, user, 0, 10, source="dkb")
    _snap(db, user, 0, 5, source="scalable")
    db.commit()
    perf = _run(db, user, {_day(0): 100.0, _day(1): 90.0}, bench={})
    assert perf["value_start_eur"] == pytest.approx(1500.0)
    assert perf["twr"] == pytest.approx(-0.10)


def _dividend(db, user, i, amount, isin="IE00B4L5Y983"):
    from app.foundation.models.entities import TaxLedgerEvent
    d = D0 + timedelta(days=i)
    db.add(TaxLedgerEvent(user_id=user.id, tax_year=d.year, event_date=d, event_type="dividend", isin=isin,
                          gross_eur=Decimal(str(amount))))


def test_dividend_counts_once_in_twr_and_once_in_irr():
    db = _memory_db()
    user = User(username="u", password_hash="x")
    db.add(user)
    db.commit()
    # Priced by the broker alone, as traded: the payout is not in the prices.
    _snap(db, user, 0, 10, price=100)
    _snap(db, user, 1, 10, price=100)
    _dividend(db, user, 1, 50)
    _dividend(db, user, 1, 999, isin="US0000000000")  # a fund this book never held
    db.commit()
    perf = _run(db, user, {}, bench={})
    assert perf["twr"] == pytest.approx(0.05)  # 50 on 1,000
    # The dividend leaves the book as cash: a -50 flow, so contributions are -50, once.
    assert perf["net_contributions_eur"] == pytest.approx(-50.0)


def test_weekend_dividend_lands_on_the_next_priced_day():
    db = _memory_db()
    user = User(username="u", password_hash="x")
    db.add(user)
    db.commit()
    _snap(db, user, 0, 10, price=100)
    _snap(db, user, 3, 10, price=100)
    _dividend(db, user, 1, 30)  # day 1 has no price and no snapshot
    db.commit()
    perf = _run(db, user, {}, bench={})
    assert perf["twr"] == pytest.approx(0.03)


def test_a_broker_appearing_later_is_a_flow_not_return():
    db = _memory_db()
    user = User(username="u", password_hash="x")
    db.add(user)
    db.commit()
    _snap(db, user, 0, 10, source="dkb")
    _snap(db, user, 1, 10, source="dkb")
    _snap(db, user, 1, 5, source="scalable")
    db.commit()
    perf = _run(db, user, {_day(0): 100.0, _day(1): 100.0}, bench={})
    assert perf["twr"] == pytest.approx(0.0)
    assert perf["net_contributions_eur"] == pytest.approx(500.0)


def test_end_cuts_the_series_and_ignores_a_fund_bought_later():
    db = _memory_db()
    user = User(username="u", password_hash="x")
    db.add(user)
    db.commit()
    _snap(db, user, 0, 10)
    _snap(db, user, 3, 10)
    # Bought on day 5, after the end: it has no price at all.
    db.add(BookPositionSnapshot(
        user_id=user.id, snapshot_date=D0 + timedelta(days=5), source="dkb", account_id="a1",
        isin="IE0000000001", ticker=None, name="New fund", quantity=Decimal("1"), currency="EUR",
    ))
    db.commit()
    prices = {_day(i): 100.0 + i for i in range(7)}

    def closes(_db, symbol, days=730, **kw):
        return prices if symbol == "EUNL.DE" else {}
    with patch("app.foundation.eur_prices.eur_closes", side_effect=closes), \
            patch("app.foundation.isin_lookup.resolve_isin", return_value=None):
        whole = book_performance.compute_book_performance(db, user.id, benchmark="BENCH")
        cut = book_performance.compute_book_performance(db, user.id, benchmark="BENCH", end=D0 + timedelta(days=3))
    assert whole["unpriced"] == ["IE0000000001"]
    assert cut["unpriced"] == [] and cut["end"] == _day(3)
    assert cut["twr"] == pytest.approx(103.0 / 100.0 - 1.0)


def test_dividend_counts_what_reached_the_account_not_the_gross():
    from app.foundation.models.entities import TaxLedgerEvent

    db = _memory_db()
    user = User(username="u", password_hash="x")
    db.add(user)
    db.commit()
    _snap(db, user, 0, 10, price=100)
    _snap(db, user, 1, 10, price=100)
    d = D0 + timedelta(days=1)
    db.add(TaxLedgerEvent(user_id=user.id, tax_year=d.year, event_date=d, event_type="dividend",
                          isin="IE00B4L5Y983", gross_eur=Decimal("100"), withheld_eur=Decimal("26.375"),
                          foreign_wht_eur=Decimal("15")))
    db.commit()
    perf = _run(db, user, {}, bench={})
    assert perf["twr"] == pytest.approx(0.05862, abs=1e-4)      # 58.625 on 1,000, not 100


def test_a_payout_the_adjusted_closes_already_hold_is_not_added_again():
    from app.foundation.models.entities import TaxLedgerEvent

    db = _memory_db()
    user = User(username="u", password_hash="x")
    db.add(user)
    db.commit()
    _snap(db, user, 0, 10)
    d = D0 + timedelta(days=1)
    db.add(TaxLedgerEvent(user_id=user.id, tax_year=d.year, event_date=d, event_type="dividend",
                          isin="IE00B4L5Y983", gross_eur=Decimal("50"), foreign_wht_eur=Decimal("7.5")))
    db.commit()
    # Traded at 100 before the 5-euro payout and at 95 after it: nothing earned but the tax lost.
    # The stored closes are adjusted, so they read 95 on both days.
    perf = _run(db, user, {_day(0): 95.0, _day(1): 95.0}, bench={})
    assert perf["twr"] == pytest.approx(-7.5 / 950)
    assert perf["net_contributions_eur"] == pytest.approx(0.0)
    assert perf["irr_period"] == pytest.approx(-7.5 / 950, abs=1e-4)


def test_a_new_line_without_a_price_does_not_count_the_day_twice():
    db = _memory_db()
    user = User(username="u", password_hash="x")
    db.add(user)
    db.commit()
    for i in (0, 1, 2):
        _snap(db, user, i, 10)
    for i in (1, 2):
        db.add(BookPositionSnapshot(
            user_id=user.id, snapshot_date=D0 + timedelta(days=i), source="dkb", account_id="a2",
            isin="IE00BK5BQT80", ticker="VWCE.DE", name="FTSE All-World", quantity=Decimal("1"), currency="EUR"))
    db.commit()
    own = {_day(0): 100.0, _day(1): 110.0, _day(2): 110.0}

    def closes(_db, symbol, days=730, **kw):
        return {"EUNL.DE": own, "VWCE.DE": {_day(2): 50.0}}.get(symbol, {})

    with patch("app.foundation.eur_prices.eur_closes", side_effect=closes):
        perf = book_performance.compute_book_performance(db, user.id, benchmark="BENCH")
    assert perf["twr"] == pytest.approx(0.10)  # +10 % on day 1, nothing on day 2
    assert perf["net_contributions_eur"] == pytest.approx(50.0)


def test_one_missing_price_costs_one_day_not_two(monkeypatch):
    db = _memory_db()
    user = User(username="u", password_hash="x")
    db.add(user)
    db.commit()
    for i in (0, 1, 2, 3):
        _snap(db, user, i, 10)
        db.add(BookPositionSnapshot(
            user_id=user.id, snapshot_date=D0 + timedelta(days=i), source="dkb", account_id="a2",
            isin="IE00BK5BQT80", ticker="VWCE.DE", name="FTSE All-World", quantity=Decimal("10"), currency="EUR"))
    db.commit()
    monkeypatch.setattr(book_performance, "MAX_PRICE_CARRY_DAYS", 0)
    a = {_day(0): 100.0, _day(1): 100.0, _day(2): 100.0, _day(3): 110.0}
    b = {_day(0): 100.0, _day(1): 100.0, _day(3): 100.0}          # no price on day 2

    def closes(_db, symbol, days=730, **kw):
        return {} if symbol == "BENCH" else (a if symbol == "EUNL.DE" else b)

    with patch("app.foundation.eur_prices.eur_closes", side_effect=closes):
        perf = book_performance.compute_book_performance(db, user.id, benchmark="BENCH")
    assert perf["twr"] == pytest.approx(0.05)       # 2,000 on day 1 -> 2,100 on day 3
    assert perf["days_without_full_prices"] == 1


def test_simple_mix_is_an_equal_weight_daily_rebalanced_index():
    days = ["2026-01-01", "2026-01-02", "2026-01-03"]
    up = {d: v for d, v in zip(days, (100.0, 110.0, 110.0), strict=True)}   # +10 %, 0
    flat = {d: 50.0 for d in days}
    gold = {d: v for d, v in zip(days, (10.0, 10.0, 11.0), strict=True)}    # 0, +10 %
    lookups = [book_performance._price_lookup(s)[1] for s in (up, flat, gold)]
    out = book_performance.simple_mix_index(days, lookups)
    assert out[0] == 100.0
    assert out[1] == pytest.approx(100.0 * (1 + 0.10 / 3))
    assert out[2] == pytest.approx(out[1] * (1 + 0.10 / 3))


def test_simple_mix_needs_every_asset_on_day_one_and_carries_a_gap():
    days = ["2026-01-01", "2026-01-02"]
    ok = book_performance._price_lookup({"2026-01-01": 10.0, "2026-01-02": 11.0})[1]
    late = book_performance._price_lookup({"2026-01-02": 5.0})[1]
    assert book_performance.simple_mix_index(days, [ok, late]) == [None, None]
    assert book_performance.simple_mix_index([], [ok]) == []
    assert book_performance.simple_mix_index(days, []) == [None, None]
    far = ["2026-01-01", "2026-02-15"]
    ok2 = book_performance._price_lookup({"2026-01-01": 10.0, "2026-02-15": 11.0})[1]
    stale = book_performance._price_lookup({"2026-01-01": 10.0})[1]
    # no fresh price for one asset on the second day: the index carries, it does not drop the asset
    assert book_performance.simple_mix_index(far, [ok2, stale]) == [100.0, None]  # a gap at the end is not today's level
    mid = ["2026-01-01", "2026-02-15", "2026-02-16"]
    ok3 = book_performance._price_lookup({"2026-01-01": 10.0, "2026-02-15": 10.0, "2026-02-16": 11.0})[1]
    back = book_performance._price_lookup({"2026-01-01": 10.0, "2026-02-16": 11.0})[1]
    assert book_performance.simple_mix_index(mid, [ok3, back]) == [100.0, 100.0, 110.0]  # carried, then both catch up


def test_book_performance_uses_all_three_comparator_tickers():
    db = _memory_db()
    user = User(username="u", password_hash="x")
    db.add(user)
    db.commit()
    _snap(db, user, 0, 10)
    db.commit()
    own = {_day(0): 100.0, _day(1): 100.0}
    by_symbol = {
        "SPY": {_day(0): 100.0, _day(1): 120.0},   # +20 %
        "AGG": {_day(0): 100.0, _day(1): 100.0},   # 0
        "GLD": {_day(0): 100.0, _day(1): 100.0},   # 0
    }

    def closes(_db, symbol, days=730, **kw):
        return by_symbol.get(symbol, own)

    with patch("app.foundation.eur_prices.eur_closes", side_effect=closes):
        perf = book_performance.compute_book_performance(db, user.id, benchmark="BENCH")
    assert perf["simple_mix_return"] == pytest.approx(0.20 / 3)  # all three tickers read; a wrong one would give 0 or 20 %


def test_book_performance_carries_the_simple_mix():
    db = _memory_db()
    user = User(username="u", password_hash="x")
    db.add(user)
    db.commit()
    _snap(db, user, 0, 10)
    db.commit()
    prices = {_day(0): 100.0, _day(1): 110.0, _day(2): 110.0}
    perf = _run(db, user, prices, bench={_day(0): 50.0, _day(1): 55.0, _day(2): 55.0})
    assert perf["simple_mix"] == ["SPY", "AGG", "GLD"]
    assert perf["simple_mix_return"] == pytest.approx(0.10)
    assert perf["simple_mix_annualised"] is None  # under a year
    assert perf["series"][0]["simple_mix"] == 100.0


def test_usd_rate_note_says_value_and_age(monkeypatch):
    from datetime import date

    from app.foundation import ecb_fx

    monkeypatch.setattr(ecb_fx, "market_eur_per_unit", lambda _db, _ccy, _on: (0.85123, 2))
    note = book_performance.usd_rate_note(None, date(2026, 12, 17))
    assert note == {"eur_per_usd": 0.8512, "as_of": "2026-12-15", "age_days": 2}
    monkeypatch.setattr(ecb_fx, "market_eur_per_unit", lambda _db, _ccy, _on: (None, None))
    assert book_performance.usd_rate_note(None, date(2026, 12, 17)) is None
