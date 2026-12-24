"""Time-weighted return of the real book (every broker), in EUR, with an IRR.

The Quant Lab used to plot today's weights applied to two years of prices:
a hindsight index in which a fund bought last month had been held all along
and every savings-plan purchase counted as return. The book's own return is
a time-weighted unit value (GIPS 2020, provision 2.A.20 ff.), here valued
daily:

    r_t = (sum_i q_i(t-1) P_i(t) + D_t) / sum_i q_i(t-1) P_i(t-1) - 1
    U_t = U_(t-1) (1 + r_t),       U_0 = 100

``q_i(t)`` is the quantity of instrument ``i`` held at the end of day ``t``
(``BookPositionSnapshot``, carried forward between snapshots), ``P_i`` its
close in EUR (``eur_prices``, the broker's own price where no market close
exists) and ``D_t`` the day's payouts that the prices do not hold yet. Stored
closes are dividend-adjusted, so a payout is already in their return: only the
tax withheld from it is taken off (``D_t = -tax``). A line that only its broker
prices, as traded, gets the payout that reached the account. The day's buys and
sells are flows at the close, ``C_t = V_t - sum_i q_i(t-1) P_i(t) - D_t``
(without the tax), so they never count as return. This is the textbook ``U_(i+1) = U_i V_(i+1) / (V_i + C_i)``
with flows booked at end of day.

The money-weighted return (XIRR) of the same flows says what the investor
earned on the money actually put in, timing included. Neither is annualised
over less than a year (GIPS 2.A.24).
"""
from __future__ import annotations

import logging
import math
from bisect import bisect_right
from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from scipy.optimize import brentq
from sqlalchemy.orm import Session
from app.foundation.comparators import UCITS_MIX, comparator_indexes
from app.foundation.lang import tr

logger = logging.getLogger(__name__)

# A price older than this many calendar days is not carried forward.
MAX_PRICE_CARRY_DAYS = 5
DAYS_PER_YEAR = 365.0
#: The simple comparator (roadmap N6; Wallberg and Karolin 2026 found fixed weights hard to beat):
#: equal weights in US stocks, bonds and gold, rebalanced daily, in EUR.
SIMPLE_MIX = ("SPY", "AGG", "GLD")


def usd_rate_note(db: Session, today: date | None = None) -> dict[str, Any] | None:
    """The USD rate behind the EUR figures of US assets (the simple mix): its value and how old it is (roadmap B4).

    Read from the stored FX bars, the same source ``eur_closes`` converts with; no network. ``None`` without a rate.
    """
    from app.foundation import ecb_fx

    day = today or date.today()
    value, age = ecb_fx.market_eur_per_unit(db, "USD", day)
    if value is None or age is None:
        return None
    return {"eur_per_usd": round(value, 4), "as_of": (day - timedelta(days=age)).isoformat(), "age_days": age}


def simple_mix_index(days: list[str], lookups: list[Any]) -> list[float | None]:
    """Equal-weight, daily-rebalanced index of the *lookups* on *days*, 100 at the first priced day.

    ``None`` for every day when any asset has no price on the first day; a day on which
    an asset has no price carries the index (no return) rather than dropping the asset.
    """
    if not days or not lookups:
        return [None] * len(days)
    first = [lk(days[0]) for lk in lookups]
    if any(v is None or v <= 0 for v in first):
        return [None] * len(days)
    out: list[float | None] = [100.0]
    gap = [False]
    prev: list[float] = [float(v) for v in first if v is not None]
    level = 100.0
    for day in days[1:]:
        now = [lk(day) for lk in lookups]
        complete = all(n is not None for n in now)
        if complete:
            cur = [float(n) for n in now if n is not None]
            level *= 1.0 + sum(c / p - 1.0 for c, p in zip(cur, prev, strict=True)) / len(cur)
            prev = cur
        gap.append(not complete)
        out.append(round(level, 6))
    # A gap is carried while a later day has every price again; one that runs to the end of the window would show
    # an old level as today's, so those trailing days stay None (the benchmark does the same).
    i = len(out) - 1
    while i > 0 and gap[i]:
        out[i] = None
        i -= 1
    return out


def xirr(flows: list[tuple[date, float]]) -> float | None:
    """Annual rate r with sum CF_i / (1 + r)^((t_i - t_0) / 365) = 0.

    Flows from the investor's side: money put in is negative, the final
    value positive. ``None`` when there is no sign change or no root.
    """
    flows = [(d, a) for d, a in flows if a != 0]
    if len(flows) < 2 or not (any(a < 0 for _, a in flows) and any(a > 0 for _, a in flows)):
        return None
    t0 = min(d for d, _ in flows)

    def npv(rate: float) -> float:
        return sum(a / (1.0 + rate) ** ((d - t0).days / DAYS_PER_YEAR) for d, a in flows)

    lo, hi = -0.9999, 10.0
    try:
        if npv(lo) * npv(hi) > 0:
            hi = 1000.0
            if npv(lo) * npv(hi) > 0:
                return None
        root = brentq(npv, lo, hi, xtol=1e-10, maxiter=500)
        return float(root)  # type: ignore[arg-type]
    except (ValueError, OverflowError, ZeroDivisionError):
        return None


def _period_rate(annual: float | None, days: int) -> float | None:
    if annual is None:
        return None
    return (1.0 + annual) ** (days / DAYS_PER_YEAR) - 1.0


def _price_lookup(series: dict[str, float]):
    keys = sorted(series)

    def at(day: str) -> float | None:
        i = bisect_right(keys, day) - 1
        if i < 0:
            return None
        if (date.fromisoformat(day) - date.fromisoformat(keys[i])).days > MAX_PRICE_CARRY_DAYS:
            return None
        return series[keys[i]]

    return keys, at


def _load_holdings(db: Session, user_id: str, start: date | None, end: date | None = None):
    """({day: {isin: qty}}, {isin: meta}, {day: {isin: broker price}}) from the snapshots."""
    from app.foundation.models.entities import BookPositionSnapshot

    query = db.query(BookPositionSnapshot).filter(BookPositionSnapshot.user_id == user_id)
    if start is not None:
        query = query.filter(BookPositionSnapshot.snapshot_date >= start - timedelta(days=MAX_PRICE_CARRY_DAYS))
    if end is not None:
        query = query.filter(BookPositionSnapshot.snapshot_date <= end)
    by_day: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    broker_price: dict[str, dict[str, float]] = defaultdict(dict)
    meta: dict[str, dict[str, Any]] = {}
    for row in query.order_by(BookPositionSnapshot.snapshot_date).all():
        day = row.snapshot_date.isoformat()
        isin = (row.isin or "").upper()
        qty = float(row.quantity or 0)
        by_day[day][isin] += qty
        m = meta.setdefault(isin, {"isin": isin, "ticker": None, "name": row.name, "sources": set()})
        m["ticker"] = row.ticker or m["ticker"]
        m["sources"].add(row.source)
        price = None
        if row.current_value is not None and qty > 0 and float(row.current_value) > 0:
            price = float(row.current_value) / qty
        elif row.current_price is not None and float(row.current_price) > 0:
            price = float(row.current_price)
        if price and (row.currency or "EUR").upper() == "EUR":
            broker_price[isin][day] = price
    return {d: dict(v) for d, v in by_day.items()}, meta, broker_price


def _dividends_by_day(
    db: Session, user_id: str, start: str, *, adjusted: set[str], as_traded: set[str]
) -> tuple[dict[str, float], dict[str, float]]:
    """``({day: payouts to add}, {day: tax to take off})`` for the priced lines of the book.

    *adjusted* lines are priced by dividend-adjusted closes, which already hold every payout: adding it again counted
    it twice. Of theirs only the tax withheld (in Germany and abroad) is missing. *as_traded* lines, priced by the
    broker alone, get what reached the account.
    """
    from app.foundation.models.entities import TaxLedgerEvent

    paid: dict[str, float] = defaultdict(float)
    taxed: dict[str, float] = defaultdict(float)
    for ev in (
        db.query(TaxLedgerEvent)
        .filter(TaxLedgerEvent.user_id == user_id, TaxLedgerEvent.event_type == "dividend")
        .all()
    ):
        day = ev.event_date.isoformat()
        if day < start:
            continue
        isin = (ev.isin or "").upper()
        tax = float(ev.withheld_eur or 0) + float(ev.foreign_wht_eur or 0)
        # A dividend of a fund the snapshots never held, or never priced, is not part of this book's return.
        if isin in as_traded:
            paid[day] += float(ev.gross_eur or 0) - tax
        elif tax and (not isin or isin in adjusted):
            taxed[day] += tax
    return dict(paid), dict(taxed)


def compute_book_performance(
    db: Session, user_id: str, *, benchmark: str | None = None, start: date | None = None,
    end: date | None = None,
) -> dict[str, Any]:
    """Unit value, value, flows, TWR, IRR and a rebased EUR benchmark of the book.

    *end* (default today) cuts the series, the holdings and the price checks at that day.
    """
    from app.foundation.eur_prices import benchmark_ticker, eur_closes
    from app.foundation.isin_lookup import resolve_isin

    holdings, meta, broker_price = _load_holdings(db, user_id, start, end)
    base: dict[str, Any] = {"available": False, "currency": "EUR", "series": [], "estimate": True}
    if len(holdings) < 1:
        return {**base, "reason": tr("No position snapshots yet. They are taken after every sync and at 20:00 UTC.", "Noch keine Positionsstände. Sie werden nach jedem Abgleich und um 20:00 UTC erfasst.")}
    snap_days = sorted(holdings)
    first = max(snap_days[0], start.isoformat()) if start else snap_days[0]
    today = min(date.today(), end).isoformat() if end else date.today().isoformat()

    rate_cache: dict[str, dict[str, float] | None] = {}
    span_days = (date.today() - date.fromisoformat(first)).days + 15
    lookups: dict[str, Any] = {}
    calendar: set[str] = set()
    unpriced: list[str] = []
    adjusted: set[str] = set()  # priced by stored closes, which are dividend-adjusted
    for isin, m in meta.items():
        ticker = m["ticker"] or resolve_isin(isin, db)
        m["ticker"] = ticker
        closes = eur_closes(db, ticker, days=span_days, rate_cache=rate_cache) if ticker else {}
        series = {d: p for d, p in closes.items() if d >= first}
        if series:
            adjusted.add(isin)
        # The broker's own EUR price fills days without a market close.
        for d, p in broker_price.get(isin, {}).items():
            if d >= first:
                series.setdefault(d, p)
        if not series:
            unpriced.append(isin)
            continue
        calendar.update(series)
        lookups[isin] = _price_lookup(series)[1]
    calendar.update(d for d in snap_days if d >= first)
    days = sorted(d for d in calendar if first <= d <= today)
    if len(days) < 2:
        return {**base, "reason": tr("Fewer than two priced days since the first snapshot.", "Seit dem ersten Stand gibt es weniger als zwei Tage mit Kursen."), "unpriced": unpriced}

    def held_on(day: str) -> dict[str, float]:
        i = bisect_right(snap_days, day) - 1
        return holdings[snap_days[i]] if i >= 0 else {}

    def value(qty: dict[str, float], day: str) -> tuple[float, bool]:
        total, complete = 0.0, True
        for isin, q in qty.items():
            if q == 0 or isin not in lookups:
                continue
            p = lookups[isin](day)
            if p is None:
                complete = False
                continue
            total += q * p
        return total, complete

    def on_grid(by_date: dict[str, float]) -> dict[str, float]:
        """Paid on a day without a price (weekend, holiday): it counts on the next day in the grid."""
        out: dict[str, float] = defaultdict(float)
        for ddate, amount in by_date.items():
            i = bisect_right(days, ddate)
            i = i - 1 if i > 0 and days[i - 1] == ddate else i
            out[days[min(i, len(days) - 1)]] += amount
        return out

    dividends, dividend_tax = (
        on_grid(d) for d in _dividends_by_day(db, user_id, first, adjusted=adjusted, as_traded=set(lookups) - adjusted))
    bench_symbol = (benchmark or benchmark_ticker(db)).upper()
    bench_closes = eur_closes(db, bench_symbol, days=span_days, rate_cache=rate_cache)
    bench_at = _price_lookup(bench_closes)[1] if bench_closes else (lambda _day: None)

    mix_lookups = []
    for sym in SIMPLE_MIX:
        closes = eur_closes(db, sym, days=span_days, rate_cache=rate_cache)
        if closes:
            mix_lookups.append(_price_lookup(closes)[1])
    mix = simple_mix_index(days, mix_lookups) if len(mix_lookups) == len(SIMPLE_MIX) else [None] * len(days)
    simple = comparator_indexes(db, days, rate_cache=rate_cache)

    unit = 100.0
    q_prev = held_on(days[0])
    v_prev, _ = value(q_prev, days[0])
    b0 = bench_at(days[0])
    series = [{"date": days[0], "unit_value": unit, "value": round(v_prev, 2), "net_flow": 0.0,
               "benchmark": 100.0 if b0 else None, "simple_mix": mix[0]}]
    irr_flows: list[tuple[date, float]] = [(date.fromisoformat(days[0]), -v_prev)]
    contributions = 0.0
    gaps = 0
    # The last day whose whole book was priced: the unit value moves from there, so a day with a missing price
    # costs nothing but its own return (it used to drop the next day's return as well, plan 2026-11-12, WP10).
    ref_q, ref_v, div_acc = q_prev, v_prev, 0.0
    # Units bought or sold on a day their ISIN had no price: the flow is booked
    # on its next priced day. It was dropped, and the IRR then read the units
    # as a gain (audit 2026-11-15, 2.26).
    pending_units: dict[str, float] = {}
    for day_i, day in enumerate(days[1:], start=1):
        gross, _ = value(q_prev, day)
        div, tax = dividends.get(day, 0.0), dividend_tax.get(day, 0.0)
        div_acc += div - tax
        ref_gross, ref_complete = value(ref_q, day)
        q_now = held_on(day)
        v_now, now_complete = value(q_now, day)
        if ref_v > 0 and ref_complete:
            unit *= (ref_gross + div_acc) / ref_v
            div_acc = 0.0
            # A line bought today without a price yet: keep following yesterday's lines, from today's value (from the
            # old value, today's return would count again tomorrow).
            ref_q, ref_v = (q_now, v_now) if now_complete else (ref_q, ref_gross)
        else:
            gaps += 1
        flow = v_now - gross - div
        for isin in set(q_prev) | set(q_now):
            if isin not in lookups:
                continue
            moved = q_now.get(isin, 0.0) - q_prev.get(isin, 0.0)
            if moved and lookups[isin](day) is None:
                pending_units[isin] = pending_units.get(isin, 0.0) + moved
        for isin, units in list(pending_units.items()):
            price = lookups[isin](day)
            if price is not None:
                flow += units * price
                del pending_units[isin]
        contributions += flow
        if abs(flow + tax) > 0.005:
            # The tax on a payout the closes hold in full is money the investor paid.
            irr_flows.append((date.fromisoformat(day), -(flow + tax)))
        # The dividend is already in ``flow`` (cash leaving the book), so it is not a second IRR flow.
        b = bench_at(day)
        series.append({
            "date": day, "unit_value": round(unit, 6), "value": round(v_now, 2), "net_flow": round(flow, 2),
            "benchmark": round(100.0 * b / b0, 6) if (b and b0) else None,
            "simple_mix": mix[day_i],
        })
        q_prev, v_prev = q_now, v_now

    end = date.fromisoformat(days[-1])
    begin = date.fromisoformat(days[0])
    span = (end - begin).days
    irr_flows.append((end, v_prev))
    irr = xirr(irr_flows)
    twr = unit / 100.0 - 1.0
    bench_total = (series[-1]["benchmark"] / 100.0 - 1.0) if series[-1]["benchmark"] else None
    annualise = span >= DAYS_PER_YEAR
    mix_last = series[-1]["simple_mix"]
    mix_total = (mix_last / 100.0 - 1.0) if mix_last else None
    for i, point in enumerate(series):
        point["ucits_mix"], point["calm_mix"] = simple["ucits_mix"][i], simple["calm_mix"][i]
    ucits_total, calm_total = (
        (series[-1][k] / 100.0 - 1.0) if series[-1][k] else None for k in ("ucits_mix", "calm_mix"))
    return {
        **base,
        "available": True,
        "start": days[0],
        "end": days[-1],
        "days": span,
        "benchmark": bench_symbol,
        "series": series,
        "value_start_eur": series[0]["value"],
        "value_end_eur": round(v_prev, 2),
        "net_contributions_eur": round(contributions, 2),
        "twr": twr,
        "twr_annualised": (1.0 + twr) ** (DAYS_PER_YEAR / span) - 1.0 if annualise and span > 0 else None,
        "benchmark_return": bench_total,
        "benchmark_annualised": (
            (1.0 + bench_total) ** (DAYS_PER_YEAR / span) - 1.0 if annualise and bench_total is not None else None
        ),
        "ucits_mix": list(UCITS_MIX),
        "ucits_mix_return": ucits_total,
        "ucits_mix_as_of": simple["as_of"],
        "calm_mix_return": calm_total,
        "simple_mix": list(SIMPLE_MIX),
        "simple_mix_return": mix_total,
        "fx_usd": usd_rate_note(db) if mix_total is not None else None,
        "simple_mix_annualised": (
            (1.0 + mix_total) ** (DAYS_PER_YEAR / span) - 1.0 if annualise and mix_total is not None and span > 0 else None
        ),
        "irr_annualised": irr if annualise else None,
        "irr_period": _period_rate(irr, span),
        "unpriced": unpriced,
        "days_without_full_prices": gaps,
        "method": "Daily time-weighted unit value (flows at the close), EUR; IRR = XIRR of the same flows.",
    }


def unit_value_returns(perf: dict[str, Any]) -> tuple[list[float], list[str]]:
    """Daily returns of the unit value, for risk statistics on the real book."""
    series = perf.get("series") or []
    out: list[float] = []
    dates: list[str] = []
    for prev, cur in zip(series, series[1:]):
        u0, u1 = prev["unit_value"], cur["unit_value"]
        if u0 and math.isfinite(u1 / u0):
            out.append(u1 / u0 - 1.0)
            dates.append(cur["date"])
    return out, dates
