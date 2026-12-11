from datetime import date

from conftest import _memory_db

from app.foundation import ecb_fx, fx

FRI = date(2026, 12, 11)
SUN = date(2026, 12, 13)


def _fixings(monkeypatch, table):
    monkeypatch.setattr(ecb_fx, "ecb_eur_per_unit_exact", lambda ccy, on: table.get(on))


def test_eur_is_the_identity_with_no_age():
    q = fx.rate(_memory_db(), "eur", SUN)
    assert (q.value, q.source, q.age_days) == (1.0, "identity", 0)


def test_the_ecb_fixing_of_the_day_has_age_zero(monkeypatch):
    _fixings(monkeypatch, {FRI: 0.85})
    q = fx.rate(_memory_db(), "USD", FRI, "tax")
    assert (q.value, q.source, q.age_days, q.as_of) == (0.85, "ecb", 0, FRI)


def test_a_weekend_carries_the_friday_fixing_and_says_it_is_two_days_old(monkeypatch):
    _fixings(monkeypatch, {FRI: 0.85})
    q = fx.rate(_memory_db(), "USD", SUN)
    assert q.value == 0.85 and q.age_days == 2 and q.as_of == FRI and q.ok


def test_a_tax_read_never_falls_back_to_the_market_rate(monkeypatch):
    _fixings(monkeypatch, {})
    monkeypatch.setattr(ecb_fx, "market_eur_per_unit", lambda *_a, **_k: (0.9, 0))
    db = _memory_db()
    assert fx.rate(db, "USD", FRI, "tax").source == "none"
    q = fx.rate(db, "USD", FRI, "valuation")
    assert (q.value, q.source, q.age_days) == (0.9, "market", 0)


def test_nothing_known_is_none_not_zero(monkeypatch):
    _fixings(monkeypatch, {})
    monkeypatch.setattr(ecb_fx, "market_eur_per_unit", lambda *_a, **_k: (None, None))
    q = fx.rate(_memory_db(), "USD", FRI)
    assert q.value is None and not q.ok and q.age_days is None


def test_the_old_helper_answers_with_the_ecb_fixing(monkeypatch):
    monkeypatch.setattr(ecb_fx, "ecb_eur_per_unit", lambda *_a: 0.85)
    assert ecb_fx.eur_per_unit(_memory_db(), "USD", FRI) == (0.85, "ecb")


def test_the_old_helper_falls_back_to_the_market_rate_when_the_ecb_has_none(monkeypatch):
    monkeypatch.setattr(ecb_fx, "ecb_eur_per_unit", lambda *_a: None)
    monkeypatch.setattr(ecb_fx, "market_eur_per_unit", lambda *_a: (0.9, 1))
    assert ecb_fx.eur_per_unit(_memory_db(), "USD", FRI) == (0.9, "market")
    monkeypatch.setattr(ecb_fx, "market_eur_per_unit", lambda *_a: (None, None))
    assert ecb_fx.eur_per_unit(_memory_db(), "USD", FRI) == (None, "none")
    assert ecb_fx.eur_per_unit(_memory_db(), "EUR", FRI) == (1.0, "identity")
