"""Dated FX rate provider backed by the fx_rates table (proposal P1).

``fx_cvt`` resolves live spot rates from the provider chain, but valuation needs
the rate that applied on a *given date* so historical snapshots are honest. This
module adds a persistence + resolution layer:

- exact stored rate for (base, quote, date) if present,
- for today, fetch live spot and cache it into the table,
- otherwise carry forward the last known rate on/before the date,
- inverse-pair fallback,
- else None (strict callers then raise).
"""
from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.foundation.models.entities import FxRate
from app.foundation.fx_cvt import FxRateUnavailable, get_rate as _spot_rate
from app.foundation.providers.utils import currency_unit

logger = logging.getLogger(__name__)


def _to_date(as_of: date | datetime | None) -> date:
    if as_of is None:
        return datetime.now(UTC).date()
    if isinstance(as_of, datetime):
        return as_of.date()
    return as_of


def upsert_rate(db: Session, base: str, quote: str, on: date, rate: float) -> None:
    """Insert or update the stored rate for (base, quote, on)."""
    base, quote = base.upper(), quote.upper()
    row = (
        db.query(FxRate)
        .filter(FxRate.base == base, FxRate.quote == quote, FxRate.date == on)
        .first()
    )
    if row is None:
        db.add(FxRate(base=base, quote=quote, date=on, rate=Decimal(str(rate))))
    else:
        row.rate = Decimal(str(rate))
    db.commit()


#: Always filled, whether or not a symbol is listed in it yet.
DEFAULT_CURRENCIES = ("USD", "GBP", "CHF", "SEK", "DKK", "NOK", "JPY", "CAD", "AUD")


def refresh_fx_rates(
    db: Session,
    *,
    today: date | None = None,
    days: int = 7,
    rate_fn: Any | None = None,
) -> dict[str, Any]:
    """Store ``<CCY>/EUR`` for the last *days* days from the ECB reference rates.

    ``fx_rates`` was only ever written by a spot lookup for today, and the callers that pass no date never
    reach that path, so the table stayed empty on prod (2026-12-01) and dated valuation had nothing to carry
    forward. This is its scheduled filler: every currency a stored listing is quoted in, plus
    :data:`DEFAULT_CURRENCIES`. A currency the ECB does not publish is skipped and named.
    Returns ``{written, currencies, skipped, missing}``; ``missing`` counts rates the ECB published that were not stored.
    """
    from app.foundation.ecb_fx import ecb_eur_per_unit_exact
    from app.foundation.models.entities import ListingCurrency

    published: dict[date, dict[str, float]] = {}
    fetch: Any = rate_fn
    if fetch is None:
        # One request for every currency; the per-currency data API is only the fallback when the file is
        # unavailable (a carried rate must not be stored under a later date, so exact only).
        from app.foundation.ecb_fx import fetch_recent_table

        published = fetch_recent_table()

        def _from_table(ccy: str, day: date) -> float | None:
            units = published.get(day, {}).get(ccy)
            if units:
                return 1.0 / units
            return None if published else ecb_eur_per_unit_exact(ccy, day)

        fetch = _from_table
    end = today or datetime.now(UTC).date()
    currencies: set[str] = set(DEFAULT_CURRENCIES)
    for (ccy,) in db.query(ListingCurrency.currency).distinct().all():
        if ccy:
            currencies.add(currency_unit(ccy)[0])
    currencies.discard("EUR")
    written, skipped, missing = 0, [], 0
    for ccy in sorted(currencies):
        got = False
        for back in range(max(1, days)):
            day = end - timedelta(days=back)
            if day.weekday() >= 5:
                continue
            try:
                rate = fetch(ccy, day)
            except Exception as exc:  # noqa: BLE001 - one currency never stops the rest
                logger.warning("fx refresh: %s on %s failed: %s", ccy, day, exc)
                rate = None
            if not rate and ccy in published.get(day, {}):
                missing += 1  # unreachable: the table lists it
            if rate:
                try:
                    upsert_rate(db, ccy, "EUR", day, float(rate))
                    written += 1
                    got = True
                except Exception:  # noqa: BLE001
                    db.rollback()
                    logger.warning("fx refresh: could not store %s on %s", ccy, day)
        if not got:
            skipped.append(ccy)
    return {"written": written, "currencies": len(currencies), "skipped": skipped, "missing": missing}


class FxRateProvider:
    """Resolves a conversion rate for a given date, caching provider fetches."""

    @staticmethod
    def get_rate(
        db: Any,
        base: str,
        quote: str,
        as_of: date | datetime | None = None,
    ) -> float | None:
        base = (base or "").upper()
        quote = (quote or "").upper()
        if base == quote:
            return 1.0

        # Without a session we cannot do dated lookups; fall back to live spot.
        if db is None:
            return _spot_rate(base, quote, None)

        target = _to_date(as_of)

        exact = FxRateProvider._exact(db, base, quote, target)
        if exact is not None:
            return exact

        today = datetime.now(UTC).date()
        if target >= today:
            spot = _spot_rate(base, quote, db)
            if spot is not None:
                try:
                    upsert_rate(db, base, quote, today, spot)
                except Exception:  # noqa: BLE001 — caching is best-effort
                    db.rollback()
                    logger.warning("failed to cache fx rate %s->%s", base, quote)
                return spot

        carry = FxRateProvider._carry_forward(db, base, quote, target)
        if carry is not None:
            return carry

        return None

    @staticmethod
    def _exact(db: Session, base: str, quote: str, on: date) -> float | None:
        row = (
            db.query(FxRate)
            .filter(FxRate.base == base, FxRate.quote == quote, FxRate.date == on)
            .first()
        )
        if row is not None:
            return float(row.rate)
        inv = (
            db.query(FxRate)
            .filter(FxRate.base == quote, FxRate.quote == base, FxRate.date == on)
            .first()
        )
        if inv is not None and float(inv.rate) != 0.0:
            return 1.0 / float(inv.rate)
        return None

    @staticmethod
    def _carry_forward(db: Session, base: str, quote: str, on: date) -> float | None:
        row = (
            db.query(FxRate)
            .filter(FxRate.base == base, FxRate.quote == quote, FxRate.date <= on)
            .order_by(FxRate.date.desc())
            .first()
        )
        if row is not None:
            return float(row.rate)
        inv = (
            db.query(FxRate)
            .filter(FxRate.base == quote, FxRate.quote == base, FxRate.date <= on)
            .order_by(FxRate.date.desc())
            .first()
        )
        if inv is not None and float(inv.rate) != 0.0:
            return 1.0 / float(inv.rate)
        return None


def convert(
    amount: float,
    from_currency: str,
    to_currency: str,
    db: Any,
    *,
    strict: bool = False,
    as_of: Any | None = None,
) -> float:
    """Convert an amount from one currency to another.

    When *as_of* (a date/datetime) is given, the rate that applied on that date
    is resolved via the dated ``FxRateProvider`` (table lookup → live spot for
    today → carry-forward), so historical snapshots value at their own date's
    rate. When *as_of* is None the live spot rate is used, and the last stored
    rate when the live source has none.

    When no FX rate can be resolved, returning the amount unconverted silently
    mislabels e.g. a USD figure as EUR. That failure is surfaced: a WARNING is
    logged (so it is observable rather than invisible), and callers that must
    not proceed on bad data can pass ``strict=True`` to get an FxRateUnavailable
    instead of a wrong number.
    """
    # Minor units first: upper-casing "GBp" (pence, how the LSE quotes
    # SHEL.L) would read 3,611p as GBP 3,611, a silent 100x.
    from_currency, from_div = currency_unit(from_currency)
    to_currency, to_div = currency_unit(to_currency)
    amount = amount / from_div * to_div
    if from_currency == to_currency:
        return amount

    if as_of is not None:
        rate = FxRateProvider.get_rate(db, from_currency, to_currency, as_of)
    else:
        rate = _spot_rate(from_currency, to_currency, db)
        if rate is None and not strict and isinstance(db, Session):
            # The live source is down: the last stored rate (the ECB's, refreshed daily) beats an unconverted amount,
            # which reads dollars as euros. A strict caller still gets the error.
            rate = FxRateProvider._carry_forward(db, from_currency, to_currency, _to_date(None))
    if rate is None:
        if strict:
            raise FxRateUnavailable(from_currency, to_currency)
        logger.warning(
            "FX rate unavailable for %s->%s; returning amount unconverted (value is NOT in %s)",
            from_currency,
            to_currency,
            to_currency,
        )
        return amount
    return amount * rate
