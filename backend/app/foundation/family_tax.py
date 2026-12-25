"""A family member's yearly tax estimate, from their own holdings only.

The tax cockpit reads allowance, church tax and certificates from the app-wide
settings, which describe the owner. A member gives theirs with the request and
nothing here reads those settings. Germany only; an estimate, not tax advice.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.foundation import tax_cockpit
from app.foundation.dividend_calendar import dividend_calendar
from app.foundation.live_positions import combined_positions
from app.foundation.models.entities import Holding, Portfolio
from app.foundation.tax_calc.jurisdictions.de.allowances import (
    KEST_RATE,
    SPARER_PAUSCHBETRAG_SINGLE,
    SPARER_PAUSCHBETRAG_SPOUSE,
    apply_sparer_pauschbetrag,
    kirchensteuer_amount,
    reduced_kest_amount,
    soli_amount,
)

CENT = Decimal("0.01")


def _isin_by_ticker(db: Session, user_id: str) -> dict[str, str]:
    typed = db.query(Holding).join(Portfolio).filter(Portfolio.user_id == user_id).all()
    rows = [*typed, *combined_positions(db, user_id)]
    return {r.ticker.upper(): r.isin for r in rows if r.ticker and r.isin}


def estimate(db: Session, user_id: str, *, couple: bool = False, church_pct: int = 0,
             today: date | None = None) -> dict[str, Any]:
    """What this calendar year's fund income costs in tax.

    Dividends are those of this year, paid and still expected. The
    Vorabpauschale is last year's: the bank takes it in January, so it counts
    against this year's allowance (Sec. 18(3) InvStG), as in the tax cockpit.
    """
    today = today or date.today()
    calendar = dividend_calendar(db, user_id, today=today, by_calendar_year=True)
    isins = _isin_by_ticker(db, user_id)
    etf_index = tax_cockpit._safe_etf_index()

    paid: dict[str, Decimal] = {}
    paid_last_year: dict[str, Decimal] = {}
    for ticker, amounts in calendar["by_year"].items():
        key = isins.get(ticker.upper()) or ticker.upper()
        paid[key] = paid.get(key, Decimal("0")) + Decimal(str(amounts["this"]))
        paid_last_year[key] = paid_last_year.get(key, Decimal("0")) + Decimal(str(amounts["last"]))
    dividends_gross = sum(paid.values(), Decimal("0")).quantize(CENT)
    dividends_taxable = Decimal("0")
    for key, gross in paid.items():
        # Fund payouts are partly tax-free (Sec. 20 InvStG); an unknown paper is taxed in full.
        fund_class, _ = tax_cockpit._classify_holding(user_fund_class=None, isin=key, etf_index=etf_index)
        dividends_taxable += tax_cockpit.apply_teilfreistellung(
            gross, tax_cockpit.teilfreistellung_pct_for_fund_class(fund_class))

    skipped: list[dict[str, Any]] = []
    items, _ = tax_cockpit._estimate_holdings_vorabpauschale(db, user_id, today.year - 1, skipped=skipped)
    funds: list[dict[str, Any]] = []
    vorab_taxable = Decimal("0")
    for item in items:
        # What the fund paid out that year reduces its Vorabpauschale (Sec. 18(1) InvStG).
        # A member has no booked distributions, so the cockpit helper has not taken it off yet.
        vorab = max(Decimal("0"), Decimal(str(item["vorabpauschale_eur"]))
                    - paid_last_year.get(item["isin"], Decimal("0")))
        taxable = tax_cockpit.apply_teilfreistellung(vorab, Decimal(str(item["teilfreistellung_pct"])))
        if taxable > 0:
            vorab_taxable += taxable
            funds.append({"name": item["name"], "taxable_eur": float(taxable.quantize(CENT))})

    income = (dividends_taxable + vorab_taxable).quantize(CENT)
    allowance = SPARER_PAUSCHBETRAG_SPOUSE if couple else SPARER_PAUSCHBETRAG_SINGLE
    over, used = apply_sparer_pauschbetrag(income, allowance)
    church_rate = Decimal(church_pct) / 100
    if church_rate > 0:
        kest = reduced_kest_amount(over, Decimal("0"), church_rate)
    else:
        kest = (over * KEST_RATE).quantize(CENT)
    total = kest + soli_amount(kest) + kirchensteuer_amount(kest, church_rate)
    return {
        "estimate": True,
        "not_tax_advice": True,
        "tax_year": today.year,
        "dividends_eur": float(dividends_gross),
        "dividends_taxable_eur": float(dividends_taxable.quantize(CENT)),
        "vorabpauschale_taxable_eur": float(vorab_taxable.quantize(CENT)),
        "taxable_eur": float(income),
        "allowance_eur": float(allowance),
        "allowance_left_eur": float(allowance - used),
        "tax_eur": float(total),
        "funds": funds,
        "not_estimated": sorted({s["name"] or s["ticker"] for s in skipped} | set(calendar["unreadable"])),
    }
