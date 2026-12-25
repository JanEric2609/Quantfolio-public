from datetime import date
from decimal import Decimal

from app.foundation import family_tax, tax_cockpit


def _stub(monkeypatch, *, payout, vorab):
    monkeypatch.setattr(family_tax, "dividend_calendar", lambda db, uid, **kw: {
        "items_12m": [{"ticker": "ABC", "amount_eur": payout}], "unreadable": ["XYZ"]})
    monkeypatch.setattr(family_tax, "_isin_by_ticker", lambda db, uid: {"ABC": "DE000ABC0001"})
    monkeypatch.setattr(tax_cockpit, "_safe_etf_index", lambda: {})
    monkeypatch.setattr(tax_cockpit, "_estimate_holdings_vorabpauschale", lambda db, uid, year, skipped: ([{
        "isin": "DE000VOR0001", "name": "Fund", "vorabpauschale_eur": vorab, "teilfreistellung_pct": 0.3,
    }], Decimal("0")))


def test_tax_is_charged_above_the_allowance(monkeypatch):
    _stub(monkeypatch, payout=1500.0, vorab=1000.0)
    out = family_tax.estimate(None, "u", today=date(2026, 12, 25))
    # 1500 dividends (unknown paper, taxed in full) + 700 of the fund's 1000, less 1000.
    assert out["taxable_eur"] == 2200
    assert out["allowance_left_eur"] == 0
    assert out["tax_eur"] == 316.5  # 1200 x 25 % plus 5.5 % soli
    assert out["not_estimated"] == ["XYZ"]
    assert family_tax.estimate(None, "u", church_pct=9, today=date(2026, 12, 25))["tax_eur"] > out["tax_eur"]


def test_a_payout_reduces_the_same_funds_vorabpauschale(monkeypatch):
    _stub(monkeypatch, payout=300.0, vorab=200.0)
    monkeypatch.setattr(family_tax, "_isin_by_ticker", lambda db, uid: {"ABC": "DE000VOR0001"})
    out = family_tax.estimate(None, "u", couple=True, today=date(2026, 12, 25))
    assert out["vorabpauschale_taxable_eur"] == 0 and out["funds"] == []
    assert out["tax_eur"] == 0 and out["allowance_left_eur"] == 1700
