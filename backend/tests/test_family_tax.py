from datetime import date
from decimal import Decimal

from app.foundation import family_tax, tax_cockpit


def _stub(monkeypatch, *, payout, vorab, last=0.0):
    years = []
    monkeypatch.setattr(family_tax, "dividend_calendar", lambda db, uid, **kw: {
        "by_year": {"ABC": {"this": payout, "last": last}}, "unreadable": ["XYZ"]})
    monkeypatch.setattr(family_tax, "_isin_by_ticker", lambda db, uid: {"ABC": "DE000ABC0001"})
    monkeypatch.setattr(tax_cockpit, "_safe_etf_index", lambda: {})
    monkeypatch.setattr(tax_cockpit, "_estimate_holdings_vorabpauschale", lambda db, uid, year, skipped: (years.append(year) or [{
        "isin": "DE000VOR0001", "name": "Fund", "vorabpauschale_eur": vorab, "teilfreistellung_pct": 0.3,
    }], Decimal("0")))
    return years


def test_tax_is_charged_above_the_allowance(monkeypatch):
    years = _stub(monkeypatch, payout=1500.0, vorab=1000.0)
    out = family_tax.estimate(None, "u", today=date(2026, 12, 25))
    assert years == [2025]  # charged in January 2026, so it belongs to 2026
    # 1500 dividends (unknown paper, taxed in full) + 700 of the fund's 1000, less 1000.
    assert out["taxable_eur"] == 2200
    assert out["allowance_left_eur"] == 0
    assert out["tax_eur"] == 316.5  # 1200 x 25 % plus 5.5 % soli
    assert out["not_estimated"] == ["XYZ"]
    assert family_tax.estimate(None, "u", church_pct=9, today=date(2026, 12, 25))["tax_eur"] > out["tax_eur"]


def test_last_years_payout_reduces_the_same_funds_vorabpauschale(monkeypatch):
    _stub(monkeypatch, payout=300.0, vorab=200.0, last=300.0)
    monkeypatch.setattr(family_tax, "_isin_by_ticker", lambda db, uid: {"ABC": "DE000VOR0001"})
    out = family_tax.estimate(None, "u", couple=True, today=date(2026, 12, 25))
    assert out["vorabpauschale_taxable_eur"] == 0 and out["funds"] == []
    assert out["tax_eur"] == 0 and out["allowance_left_eur"] == 1700


def test_calendar_splits_payouts_by_year(monkeypatch):
    from app.foundation import dividend_calendar as cal

    monkeypatch.setattr(cal, "_held", lambda db, uid: [cal._Held("ABC", "A", Decimal("10"))])
    monkeypatch.setattr(cal, "_histories", lambda db, tickers, start: {"ABC": [
        {"ex_date": "2025-03-01", "amount": 1.0}, {"ex_date": "2026-03-01", "amount": 2.0},
        {"ex_date": "2026-12-30", "amount": 3.0}, {"ex_date": "2027-03-01", "amount": 9.0},
    ]})
    monkeypatch.setattr(cal, "eur_price", lambda db, ticker, price, on=None: price)
    monkeypatch.setattr(cal, "received_last_12m", lambda db, uid, today: 0.0)
    out = cal.dividend_calendar(None, "u", today=date(2026, 12, 25), by_calendar_year=True)
    assert out["by_year"] == {"ABC": {"this": 50.0, "last": 10.0}}
