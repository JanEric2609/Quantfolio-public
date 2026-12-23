"""Warrants held at a broker: terms, value, implied volatility, Greeks, exposure (ADR 0026).

Scalable sells bank-issued warrants (Optionsscheine) and knock-outs; it does
not let a retail account write options. The holdings feed types them
DERIVATIVE and names them ("Anthropic Put 100,00 VON") but carries no expiry,
ratio or strike currency, so the owner enters those once
(:class:`~app.foundation.models.entities.DerivativeTerms`). From them and the
underlying's close this module works out what the price implies:

* the implied volatility (the volatility a model price needs to match the
  broker's mid), from Black-Scholes for a European warrant and a
  Leisen-Reimer tree for an American one;
* delta, gamma, theta and vega by finite differences on the same pricer;
* the stock-equivalent exposure in EUR (``delta x ratio x quantity x price``;
  negative for a put), the time decay per day, the break-even at expiry and
  the value at expiry for a few moves of the underlying.

Everything is an estimate: the risk-free rate is the EUR one for every
currency (it moves a one-month price by well under 1 %), the dividends are the
stored schedule of cash dividends (escrowed model, ex-dates projected from the
payment history) or, without one, the stored continuous yield, and a warrant's price carries the issuer's margin, which is
what :mod:`app.lab.options_lab` measures. Nothing here trades; the brokers
stay read-only.
"""
from __future__ import annotations

import logging
import math
import re
from datetime import UTC, date, datetime, timedelta
from functools import partial
from itertools import pairwise
from typing import Any

from sqlalchemy.orm import Session

from app.foundation.lang import day, num, tr

logger = logging.getLogger(__name__)

#: Broker security types that are options on something else.
DERIVATIVE_TYPES = frozenset({"DERIVATIVE", "WARRANT"})

#: Issuer short codes as Scalable writes them at the end of a warrant's name.
ISSUERS = {
    "VON": "Vontobel", "SG": "Société Générale", "HSBC": "HSBC", "UBS": "UBS", "BNP": "BNP Paribas",
    "MS": "Morgan Stanley", "GS": "Goldman Sachs", "DZ": "DZ Bank", "JPM": "J.P. Morgan", "CITI": "Citigroup",
    "HVB": "UniCredit (HVB)", "UC": "UniCredit", "DB": "Deutsche Bank", "COBA": "Commerzbank", "ING": "ING",
}

_NAME = re.compile(
    r"^(?P<underlying>.+?)\s+(?P<kind>put|call)\s+(?P<strike>\d[\d.]*(?:,\d+)?)(?:\s+(?P<issuer>[A-Za-z]{2,5}))?\s*$",
    re.I,
)

#: An expiry this close is flagged in the Control Center.
EXPIRY_WARNING_DAYS = 7
_TREE_STEPS = 200
#: Short rate of a non-EUR strike currency (annual fraction) when none is stored; about the USD policy rate.
#: A warrant on a USD strike is priced in USD (its EUR price is converted at spot), so the USD rate applies.
DEFAULT_FOREIGN_RATE = 0.04
#: Internal ``app_settings`` key: ``{"foreign_rate": float, "dividend_yields": {symbol: fraction}}``.
INPUTS_KEY = "derivatives_inputs_json"
#: Moves of the underlying the value-at-expiry table shows.
SCENARIO_MOVES = (-0.5, -0.3, -0.2, -0.1, 0.0, 0.1, 0.2, 0.5)


def _german_number(text: str) -> float | None:
    """``"1.234,50"`` -> 1234.5, ``"100,00"`` -> 100.0, ``"95"`` -> 95.0."""
    cleaned = text.replace(".", "").replace(",", ".") if "," in text else text
    try:
        return float(cleaned)
    except ValueError:
        return None


def parse_name(name: str | None) -> dict[str, Any] | None:
    """Underlying name, put/call, strike and issuer from a broker's warrant name, or None.

    ``"Anthropic Put 100,00 VON"`` -> ``{"underlying_name": "Anthropic", "kind": "put",
    "strike": 100.0, "issuer": "Vontobel"}``. The strike's currency is not in the name.
    """
    m = _NAME.match((name or "").strip())
    if m is None:
        return None
    strike = _german_number(m.group("strike"))
    if strike is None or strike <= 0:
        return None
    code = (m.group("issuer") or "").upper()
    return {
        "underlying_name": m.group("underlying").strip(),
        "kind": m.group("kind").lower(),
        "strike": strike,
        "issuer": ISSUERS.get(code, code or None),
    }


# ---------------------------------------------------------------------------
# Pricing
# ---------------------------------------------------------------------------


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _intrinsic(kind: str, spot: float, strike: float) -> float:
    return max(strike - spot, 0.0) if kind == "put" else max(spot - strike, 0.0)


#: Cash dividends still to come as ``((years from now, amount per share), ...)``.
Dividends = tuple[tuple[float, float], ...]
#: The PV of the dividends may not exceed this share of the spot; above it the schedule is ignored (a data error).
MAX_DIVIDEND_SHARE = 0.25


def live_dividends(dividends: Dividends | None, years: float) -> Dividends:
    """The dividends that fall strictly inside ``(0, years)``, sorted; others are paid before now or after expiry."""
    if not dividends:
        return ()
    return tuple(sorted((float(t), float(d)) for t, d in dividends if 0.0 < t < years and d > 0.0))


def pv_dividends(dividends: Dividends, rate: float, at: float = 0.0) -> float:
    """Value at time *at* of the dividends paid after it, discounted at *rate*."""
    return sum(d * math.exp(-rate * (t - at)) for t, d in dividends if t > at)


def shift_dividends(dividends: Dividends | None, by_years: float) -> Dividends:
    """The same schedule *by_years* later in the warrant's life (used for theta)."""
    return tuple((t - by_years, d) for t, d in (dividends or ()) if t - by_years > 0.0)


def black_scholes(
    kind: str, spot: float, strike: float, years: float, rate: float, vol: float, q: float = 0.0,
    dividends: Dividends | None = None,
) -> float:
    """European option price per share; *q* is the continuous dividend yield (Merton).

    *dividends* (cash, escrowed model) replaces *q*: the volatility applies to the spot less the present value of
    the dividends before expiry, which is what the price is exact for. Without dividends the price is unchanged.
    """
    live = live_dividends(dividends, years)
    if live:
        pv = pv_dividends(live, rate)
        if pv < spot * MAX_DIVIDEND_SHARE:
            spot, q = spot - pv, 0.0
    if years <= 0 or vol <= 0:
        return _intrinsic(kind, spot, strike)
    sq = vol * math.sqrt(years)
    d1 = (math.log(spot / strike) + (rate - q + 0.5 * vol * vol) * years) / sq
    d2 = d1 - sq
    disc = strike * math.exp(-rate * years)
    fwd = spot * math.exp(-q * years)
    if kind == "put":
        return disc * _norm_cdf(-d2) - fwd * _norm_cdf(-d1)
    return fwd * _norm_cdf(d1) - disc * _norm_cdf(d2)


def _lr_inversion(z: float, n: int) -> float:
    """Peizer-Pratt inversion (method 2) used by the Leisen-Reimer tree."""
    inner = 0.25 - 0.25 * math.exp(-((z / (n + 1.0 / 3.0 + 0.1 / (n + 1.0))) ** 2) * (n + 1.0 / 6.0))
    return 0.5 + math.copysign(math.sqrt(max(inner, 0.0)), z)


def binomial_american(
    kind: str, spot: float, strike: float, years: float, rate: float, vol: float, steps: int = _TREE_STEPS,
    q: float = 0.0, dividends: Dividends | None = None,
) -> float:
    """American option price per share on a Leisen-Reimer tree; *q* is the continuous dividend yield.

    *dividends* (cash) replace *q*: the tree runs on the spot less the present value of the dividends still to
    come (it stays recombining) and exercise is tested against the real spot, the node plus the dividends not yet
    paid. A call is thus exercised only just before an ex-date, and a put's early exercise shrinks before one.

    Leisen & Reimer (1996) centre the tree on the strike, so the price converges smoothly in the spot.
    A Cox-Ross-Rubinstein tree converges in a sawtooth, and a second difference of it (gamma) was off
    by up to 60 % at 200 steps. *steps* is made odd, as the method needs.
    """
    live = live_dividends(dividends, years)
    if live and pv_dividends(live, rate) >= spot * MAX_DIVIDEND_SHARE:
        live = ()  # more than a quarter of the spot in dividends is a data error, not a schedule
    if years <= 0 or vol <= 0:
        return _intrinsic(kind, spot - pv_dividends(live, rate), strike) if live else _intrinsic(kind, spot, strike)
    real_spot, cash_divs = spot, live  # exercise now pays on the real spot, whatever the tree runs on
    if live:
        q = 0.0
        spot -= pv_dividends(live, rate)
    n = steps if steps % 2 == 1 else steps + 1
    dt = years / n
    grow = math.exp((rate - q) * dt)  # cost of carry: the tree drifts at r - q, discounts at r
    sq = vol * math.sqrt(years)
    d1 = (math.log(spot / strike) + (rate - q + 0.5 * vol * vol) * years) / sq
    d2 = d1 - sq
    p = _lr_inversion(d2, n)
    p_star = _lr_inversion(d1, n)
    if not (0.0 < p < 1.0 and 0.0 < p_star < 1.0):
        # The inversion saturates for a short-dated or low-vol option far from the strike.
        return max(
            black_scholes(kind, real_spot, strike, years, rate, vol, q, cash_divs or None),
            _intrinsic(kind, real_spot, strike),
        )
    up = grow * p_star / p
    down = (grow - p * up) / (1.0 - p)
    if not 0.0 < down < up:
        return max(
            black_scholes(kind, real_spot, strike, years, rate, vol, q, cash_divs or None),
            _intrinsic(kind, real_spot, strike),
        )
    disc = math.exp(-rate * dt)
    values = [_intrinsic(kind, spot * up ** (n - i) * down ** i, strike) for i in range(n + 1)]
    for step in range(n - 1, -1, -1):
        add = pv_dividends(live, rate, step * dt) if live else 0.0  # dividends not yet paid at this step
        for i in range(step + 1):
            held = disc * (p * values[i] + (1.0 - p) * values[i + 1])
            values[i] = max(held, _intrinsic(kind, spot * up ** (step - i) * down ** i + add, strike))
    return values[0]


def option_price(
    kind: str, style: str, spot: float, strike: float, years: float, rate: float, vol: float, q: float = 0.0,
    dividends: Dividends | None = None,
) -> float:
    """The one pricer every caller uses: *dividends* (cash schedule) if given, else the continuous yield *q*."""
    if style == "american":
        return binomial_american(kind, spot, strike, years, rate, vol, q=q, dividends=dividends)
    return black_scholes(kind, spot, strike, years, rate, vol, q, dividends)


def implied_vol(
    price: float, kind: str, style: str, spot: float, strike: float, years: float, rate: float, q: float = 0.0,
    dividends: Dividends | None = None,
) -> float | None:
    """The volatility at which the model price equals *price* (per share), or None.

    None when the price is below what exercise is worth now (or the European
    lower bound), or above any price a volatility up to 1000 % gives.
    """
    if price <= 0 or spot <= 0 or strike <= 0 or years <= 0:
        return None
    lo, hi = 0.005, 10.0
    f_lo = option_price(kind, style, spot, strike, years, rate, lo, q, dividends) - price
    f_hi = option_price(kind, style, spot, strike, years, rate, hi, q, dividends) - price
    if f_lo > 0 or f_hi < 0:
        return None
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if option_price(kind, style, spot, strike, years, rate, mid, q, dividends) > price:
            hi = mid
        else:
            lo = mid
        if hi - lo < 1e-5:
            break
    return 0.5 * (lo + hi)


def greeks(
    kind: str, style: str, spot: float, strike: float, years: float, rate: float, vol: float, q: float = 0.0,
    dividends: Dividends | None = None,
) -> dict[str, float]:
    """Delta, gamma (per unit of the underlying), theta (per calendar day) and vega (per vol point)."""
    def price(s: float = spot, t: float = years, v: float = vol) -> float:
        # A day later the same dividends are a day closer.
        divs = dividends if t == years else shift_dividends(dividends, years - t)
        return option_price(kind, style, s, strike, t, rate, v, q, divs)

    h = spot * 0.01
    base, up, down = price(), price(s=spot + h), price(s=spot - h)
    day = 1.0 / 365.0
    v_low = max(vol - 0.01, 1e-4)  # vega is divided by the actual width: near the floor it is one-sided
    theta = (price(t=years - day) - base) if years > day else (_intrinsic(kind, spot, strike) - base)
    return {
        "delta": (up - down) / (2 * h),
        "gamma": (up - 2 * base + down) / (h * h),
        "theta_per_day": theta,
        "vega_per_point": (price(v=vol + 0.01) - price(v=v_low)) / (vol + 0.01 - v_low) * 0.01,
    }


# ---------------------------------------------------------------------------
# Positions
# ---------------------------------------------------------------------------


def _latest_close(db: Session, symbol: str) -> tuple[float | None, date | None]:
    from sqlalchemy import text

    try:
        row = db.execute(
            text("SELECT close, ts FROM bar_prices WHERE symbol = :s ORDER BY ts DESC LIMIT 1"), {"s": symbol},
        ).first()
    except Exception:  # noqa: BLE001 - no bar store (a bare test database)
        db.rollback()
        return None, None
    if row is None or row[0] is None:
        return None, None
    ts = row[1]
    if isinstance(ts, str):
        ts = datetime.fromisoformat(ts)
    return float(row[0]), ts.date() if isinstance(ts, datetime) else ts


def _eur_per_unit(db: Session, currency: str, on: date) -> float | None:
    from app.foundation.ecb_fx import eur_per_unit

    try:
        rate, _source = eur_per_unit(db, currency, on)
    except Exception:  # noqa: BLE001 - FX is optional here; the view says what is missing
        logger.debug("derivatives: no %s/EUR rate", currency, exc_info=True)
        return None
    return float(rate) if rate else None


def _rate(db: Session) -> float:
    from app.foundation.settings import get_risk_free_rate

    try:
        return float(get_risk_free_rate(db))
    except Exception:  # noqa: BLE001
        return 0.02


def pricing_inputs(db: Session, symbol: str, currency: str) -> tuple[float, float]:
    """``(rate, dividend_yield)`` for pricing a warrant on *symbol* with a strike in *currency*.

    EUR strikes use the EUR risk-free rate, any other currency the stored foreign rate. The yield is the
    one the evening snapshot last read for the symbol, else zero (a growth stock, or none read yet).
    """
    from app.foundation.settings import get_setting_row

    stored = get_setting_row(db, INPUTS_KEY)
    stored = stored if isinstance(stored, dict) else {}
    if currency.upper() == "EUR":
        rate = _rate(db)
    else:
        try:
            rate = float(stored.get("foreign_rate", DEFAULT_FOREIGN_RATE))
        except (TypeError, ValueError):
            rate = DEFAULT_FOREIGN_RATE
    yields = stored.get("dividend_yields")
    try:
        q = float((yields or {}).get(symbol.upper(), 0.0))
    except (TypeError, ValueError):
        q = 0.0
    return rate, min(max(q, 0.0), 0.25)


def project_dividends(
    history: list[tuple[date, float]], today: date, horizon: date, max_gap_days: int = 400,
) -> list[tuple[date, float]]:
    """Future cash dividends from the payment history: the last amount, at the cadence the last payments show.

    The cadence is the median gap of the last four payments snapped to monthly, quarterly, half-yearly or
    yearly. A stale history (nothing paid for *max_gap_days*), fewer than two payments or a lapsed payer gives
    an empty list: no schedule is better than an invented one. The result is an estimate, not a declaration.
    """
    paid = sorted((d, float(a)) for d, a in history if a and a > 0)
    if len(paid) < 2 or (today - paid[-1][0]).days > max_gap_days:
        return []
    recent = paid[-5:]
    gaps = sorted((b[0] - a[0]).days for a, b in pairwise(recent))
    gap = gaps[len(gaps) // 2]
    cadence = min((30, 91, 182, 365), key=lambda c: abs(c - gap))
    last_date, amount = paid[-1]
    out: list[tuple[date, float]] = []
    nxt = last_date
    for _ in range(40):
        nxt = nxt + timedelta(days=cadence)
        if nxt > horizon:
            break
        if nxt > today:
            out.append((nxt, amount))
    return out


def pricing_dividends(db: Session, symbol: str, today: date, expiry: date) -> Dividends | None:
    """The stored dividend schedule of *symbol* as years from *today*, those before *expiry*; None without one."""
    from app.foundation.settings import get_setting_row

    stored = get_setting_row(db, INPUTS_KEY)
    rows = ((stored.get("dividend_schedule") or {}).get(symbol.upper()) if isinstance(stored, dict) else None) or []
    out: list[tuple[float, float]] = []
    for item in rows:
        try:
            ex_date, amount = date.fromisoformat(str(item[0])), float(item[1])
        except (TypeError, ValueError, IndexError):
            continue
        if today < ex_date < expiry and amount > 0:
            out.append(((ex_date - today).days / 365.0, amount))
    return tuple(out) or None


def terms_dict(terms: Any) -> dict[str, Any]:
    return {
        "kind": terms.kind,
        "style": terms.style,
        "strike": float(terms.strike),
        "strike_currency": terms.strike_currency,
        "ratio": float(terms.ratio),
        "expiry": terms.expiry.isoformat(),
        "underlying_symbol": terms.underlying_symbol,
        "issuer": terms.issuer,
        "notes": terms.notes,
    }


def analyse(
    *,
    kind: str,
    style: str,
    strike: float,
    ratio: float,
    expiry: date,
    quantity: float,
    price_eur: float | None,
    spot: float | None,
    eur_per_unit: float | None,
    rate: float,
    today: date,
    q: float = 0.0,
    dividends: Dividends | None = None,
) -> dict[str, Any]:
    """What one warrant position's price implies. Prices are per warrant in EUR unless named per share."""
    days = (expiry - today).days
    out: dict[str, Any] = {"days_to_expiry": days, "expired": days < 0, "missing": []}
    if spot is None:
        out["missing"].append("the underlying's price")
    if eur_per_unit is None:
        out["missing"].append("an exchange rate for the strike currency")
    if price_eur is None or price_eur <= 0:
        out["missing"].append("the warrant's price")
    if out["missing"] or spot is None or eur_per_unit is None or price_eur is None:
        return out
    fx = eur_per_unit
    shares = ratio * quantity
    out["spot"] = spot
    out["intrinsic_eur"] = _intrinsic(kind, spot, strike) * ratio * fx
    out["time_value_eur"] = price_eur - out["intrinsic_eur"]
    per_share = price_eur / fx / ratio
    out["break_even"] = strike - per_share if kind == "put" else strike + per_share
    out["break_even_move"] = out["break_even"] / spot - 1.0
    out["scenarios"] = [
        {
            "move": move,
            "underlying": spot * (1.0 + move),
            "value_eur": _intrinsic(kind, spot * (1.0 + move), strike) * shares * fx,
        }
        for move in SCENARIO_MOVES
    ]
    years = days / 365.0
    if years <= 0:
        return out
    live = live_dividends(dividends, years)
    if live and pv_dividends(live, rate) >= spot * MAX_DIVIDEND_SHARE:
        live = ()
    dividends = live or None
    iv = implied_vol(per_share, kind, style, spot, strike, years, rate, q, dividends)
    out["rate"] = rate
    out["dividend_yield"] = q
    out["dividend_model"] = "cash schedule" if live else ("yield" if q > 0 else "none")
    out["dividends_before_expiry"] = [
        {"ex_date": (today + timedelta(days=round(t * 365))).isoformat(), "amount": d} for t, d in live
    ]
    out["implied_vol"] = iv
    if iv is None:
        out["missing"].append("an implied volatility (the price is outside what a model gives)")
        return out
    g = greeks(kind, style, spot, strike, years, rate, iv, q, dividends)
    out["delta"] = g["delta"]
    out["gamma"] = g["gamma"]
    out["vega_eur_per_point"] = g["vega_per_point"] * shares * fx
    out["theta_eur_per_day"] = g["theta_per_day"] * shares * fx
    # The position moves like this many EUR of the underlying (negative: a put gains when it falls).
    out["exposure_eur"] = g["delta"] * shares * spot * fx
    # Probability of finishing in the money under the same model (risk-neutral, an estimate).
    sq = iv * math.sqrt(years)
    pv = pv_dividends(live, rate)
    d2 = (math.log((spot - pv) / strike) + (rate - (0.0 if live else q) - 0.5 * iv * iv) * years) / sq
    out["prob_in_the_money"] = _norm_cdf(-d2) if kind == "put" else _norm_cdf(d2)
    return out


def derivative_positions(db: Session, user_id: str, *, today: date | None = None) -> list[dict[str, Any]]:
    """Every warrant the user's brokers report, with its terms and what its price implies."""
    from app.foundation.live_positions import combined_positions
    from app.foundation.models.entities import DerivativeQuote, DerivativeTerms

    clock = today or datetime.now(UTC).date()
    positions = [
        p for p in combined_positions(db, user_id)
        if (p.security_type or "").strip().upper() in DERIVATIVE_TYPES and p.quantity > 0
    ]
    if not positions:
        return []
    terms_by_isin = {
        t.isin: t for t in db.query(DerivativeTerms).filter(DerivativeTerms.user_id == user_id).all()
    }
    out: list[dict[str, Any]] = []
    for pos in positions:
        quantity = float(pos.quantity)
        price = float(pos.current_price) if pos.current_price is not None else None
        cost = float(pos.avg_buy_price) * quantity if pos.avg_buy_price is not None else None
        value = float(pos.value)
        row: dict[str, Any] = {
            "isin": pos.isin,
            "name": pos.name,
            "brokers": list(pos.sources),
            "quantity": quantity,
            "price_eur": price,
            "value_eur": value,
            "cost_eur": cost,
            "pnl_eur": value - cost if cost is not None else None,
            "parsed": parse_name(pos.name),
            "terms": None,
            "analysis": None,
            "listed": None,
            "estimate": True,
        }
        terms = terms_by_isin.get(pos.isin)
        if terms is not None:
            row["terms"] = terms_dict(terms)
            spot, spot_day = _latest_close(db, terms.underlying_symbol)
            fx = 1.0 if terms.strike_currency.upper() == "EUR" else _eur_per_unit(db, terms.strike_currency, clock)
            rate, q = pricing_inputs(db, terms.underlying_symbol, terms.strike_currency)
            divs = pricing_dividends(db, terms.underlying_symbol, clock, terms.expiry)
            analysis = analyse(
                kind=terms.kind, style=terms.style, strike=float(terms.strike), ratio=float(terms.ratio),
                expiry=terms.expiry, quantity=quantity, price_eur=price, spot=spot, eur_per_unit=fx,
                rate=rate, today=clock, q=q, dividends=divs,
            )
            analysis["spot_day"] = spot_day.isoformat() if spot_day else None
            # The implied volatility moves ~3 vol points for a 1 % spot error (ADR 0026 review, 2026-11-25):
            # say how old the underlying's close is, and that the warrant's price is the broker's, not a mid.
            analysis["spot_stale_days"] = (clock - spot_day).days if spot_day else None
            analysis["price_basis"] = "broker price (not a bid/ask mid)"
            row["analysis"] = analysis
            quote = (
                db.query(DerivativeQuote)
                .filter(DerivativeQuote.isin == pos.isin, DerivativeQuote.listed_iv.isnot(None))
                .order_by(DerivativeQuote.day.desc())
                .first()
            )
            if quote is not None:
                row["listed"] = {
                    "day": quote.day.isoformat(),
                    "implied_vol": quote.listed_iv,
                    "strike": quote.listed_strike,
                    "expiry": quote.listed_expiry.isoformat() if quote.listed_expiry else None,
                    "warrant_implied_vol": quote.warrant_iv,
                }
        out.append(row)
    return out


def upsert_terms(db: Session, user_id: str, isin: str, payload: dict[str, Any]) -> Any:
    """Create or replace the terms of *isin* for *user_id*; the caller commits."""
    from app.foundation.models.entities import DerivativeTerms

    row = (
        db.query(DerivativeTerms)
        .filter(DerivativeTerms.user_id == user_id, DerivativeTerms.isin == isin)
        .one_or_none()
    )
    if row is None:
        row = DerivativeTerms(user_id=user_id, isin=isin)
        db.add(row)
    for key in ("kind", "style", "strike", "strike_currency", "ratio", "expiry", "underlying_symbol", "issuer", "notes"):
        if key in payload:
            setattr(row, key, payload[key])
    row.strike_currency = (row.strike_currency or "USD").upper()
    row.underlying_symbol = row.underlying_symbol.strip().upper()
    return row


# ---------------------------------------------------------------------------
# Control Center
# ---------------------------------------------------------------------------


def attention(db: Session, *, today: date | None = None) -> list[dict[str, str]]:
    """``[{id, severity, title, detail}]`` for warrants without terms, near expiry, or past it."""
    from app.foundation.models.entities import User

    clock = today or datetime.now(UTC).date()
    items: list[dict[str, str]] = []
    for (user_id,) in db.query(User.id).all():
        try:
            rows = derivative_positions(db, user_id, today=clock)
        except Exception:  # noqa: BLE001 - one user's data never hides the rest of the list
            logger.debug("derivatives: attention failed for %s", user_id, exc_info=True)
            continue
        for row in rows:
            if row["terms"] is None:
                items.append({
                    "id": f"derivative-terms-{row['isin']}", "severity": "warning",
                    "title": tr(f"Enter the terms of {row['name']}", f"Bedingungen für {row['name']} eintragen"),
                    "detail": tr("Its expiry, ratio and strike currency are not in the broker's feed. Without them its time decay, "
                                 "break-even and expiry warning are not shown.", "Laufzeit, Bezugsverhältnis und Währung des "
                                 "Basispreises liefert der Broker nicht. Ohne sie fehlen Zeitwertverlust, Gewinnschwelle und "
                                 "Ablaufwarnung."),
                })
                continue
            days = (date.fromisoformat(row["terms"]["expiry"]) - clock).days
            if days < 0:
                items.append({
                    "id": f"derivative-expired-{row['isin']}", "severity": "info",
                    "title": tr(f"{row['name']} expired {-days} day{'s' if days != -1 else ''} ago",
                                f"{row['name']} ist seit {-days} Tag{'en' if days != -1 else ''} abgelaufen"),
                    "detail": tr("The broker still lists it. The issuer pays out what it was worth at expiry, usually within a few "
                                 "days; a worthless one is booked out.", "Der Broker führt ihn noch. Der Emittent zahlt den Wert "
                                 "bei Ablauf meist binnen weniger Tage aus; ein wertloser wird ausgebucht."),
                })
            elif days <= EXPIRY_WARNING_DAYS:
                value = row["value_eur"]
                items.append({
                    "id": f"derivative-expiry-{row['isin']}", "severity": "warning",
                    "title": tr(f"{row['name']} expires in {days} day{'s' if days != 1 else ''}",
                                f"{row['name']} läuft in {days} Tag{'en' if days != 1 else ''} ab"),
                    "detail": tr(f"Worth about {value:.2f} EUR now; what is left of its time value goes to zero by "
                                 f"{row['terms']['expiry']}. Sell it or let it run, but decide before then.",
                                 f"Derzeit etwa {num(value, '.2f')} € wert; der restliche Zeitwert ist bis "
                                 f"{day(row['terms']['expiry'])} aufgezehrt. Verkaufen oder laufen lassen, aber vorher entscheiden."),
                })
    return items


# ---------------------------------------------------------------------------
# Daily snapshot (trade_check_daily slot, 22:30 UTC)
# ---------------------------------------------------------------------------


def implied_forward(
    calls: list[tuple[float, float]], puts: list[tuple[float, float]], years: float, rate: float, spot: float | None,
) -> tuple[float, int] | None:
    """Forward price from put-call parity, ``F = K + e^{rT}(C - P)``, as ``(forward, strikes used)``.

    *calls* and *puts* are ``(strike, mid)``. Only the strikes within 10 % of *spot* (all if unknown), at least
    two, and the median over them: robust to a stale quote. It needs no dividend forecast, it contains it.
    """
    puts_by = dict(puts)
    ests = [
        k + math.exp(rate * years) * (c - puts_by[k])
        for k, c in calls
        if k in puts_by and (spot is None or abs(k / spot - 1.0) <= 0.10)
    ]
    if len(ests) < 2:
        return None
    ests.sort()
    mid = len(ests) // 2
    return (ests[mid] if len(ests) % 2 else 0.5 * (ests[mid - 1] + ests[mid]), len(ests))


def _smile_variance(smile: list[tuple[float, float]], k: float) -> tuple[float, bool]:
    """Total variance at log-moneyness *k* from a sorted ``[(k, w)]`` smile: linear, flat outside (flagged)."""
    if k <= smile[0][0]:
        return smile[0][1], k < smile[0][0]
    if k >= smile[-1][0]:
        return smile[-1][1], k > smile[-1][0]
    for (k0, w0), (k1, w1) in pairwise(smile):
        if k0 <= k <= k1:
            return (w0 if k1 == k0 else w0 + (w1 - w0) * (k - k0) / (k1 - k0)), False
    return smile[-1][1], True  # unreachable for a sorted smile


def interpolate_iv(
    slices: list[tuple[float, float, list[tuple[float, float]]]], years: float, strike: float,
) -> tuple[float, bool] | None:
    """Implied vol at (*years*, *strike*) from listed smiles; ``(vol, extrapolated)`` or None.

    *slices* are ``(years, forward, [(strike, iv)])`` per listed expiry. Each smile is turned into total variance
    ``w = iv^2 T`` against ``k = ln(K/F)``; *w* is interpolated linearly in *k* inside a smile and linearly in
    time between the two expiries around *years*, never below the shorter expiry's (calendar no-arbitrage).
    Outside the listed expiries or strikes it is held flat in *w* and flagged, as the extrapolation is a guess.
    """
    usable = []
    for t, fwd, quotes in slices:
        pts = sorted((math.log(k / fwd), iv * iv * t) for k, iv in quotes if k > 0 and iv > 0)
        if t > 0 and fwd > 0 and pts:
            usable.append((t, fwd, pts))
    if not usable or years <= 0 or strike <= 0:
        return None
    usable.sort(key=lambda x: x[0])
    var = [(t, *_smile_variance(pts, math.log(strike / fwd))) for t, fwd, pts in usable]
    extrapolated = False
    if years <= var[0][0]:
        w, extrapolated = var[0][1] * years / var[0][0], years < var[0][0] or var[0][2]
    elif years >= var[-1][0]:
        w, extrapolated = var[-1][1] * years / var[-1][0], years > var[-1][0] or var[-1][2]
    else:
        w = var[-1][1]
        for (t0, w0, e0), (t1, w1, e1) in pairwise(var):
            if t0 <= years <= t1:
                w = max(w0 + (w1 - w0) * (years - t0) / (t1 - t0), w0)
                extrapolated = e0 or e1
                break
    return math.sqrt(max(w, 0.0) / years), extrapolated


def _chain_slice(ticker: Any, expiry: date, today: date, rate: float, spot: float | None):
    """One listed expiry as an ``interpolate_iv`` slice, or None."""
    years = (expiry - today).days / 365.0
    try:
        chain = ticker.option_chain(expiry.isoformat())
        calls, puts = chain.calls, chain.puts
    except Exception:  # noqa: BLE001
        logger.debug("derivatives: option chain failed for %s", expiry, exc_info=True)
        return None
    if years <= 0 or calls is None or puts is None or calls.empty or puts.empty:
        return None

    def mids(frame: Any) -> list[tuple[float, float]]:
        if "bid" not in frame or "ask" not in frame:
            return []
        good = frame[(frame["bid"] > 0) & (frame["ask"] > frame["bid"])]
        return [(float(k), 0.5 * float(b + a)) for k, b, a in zip(good["strike"], good["bid"], good["ask"], strict=False)]

    parity = implied_forward(mids(calls), mids(puts), years, rate, spot)
    forward = parity[0] if parity else (spot * math.exp(rate * years) if spot else None)
    if not forward:
        return None
    quotes: dict[float, list[float]] = {}
    for frame in (puts, calls):
        for k, iv in zip(frame["strike"], frame["impliedVolatility"], strict=False):
            if iv > 0.01 and (k < forward) == (frame is puts):  # out-of-the-money side only: the liquid quote
                quotes.setdefault(float(k), []).append(float(iv))
    points = [(k, sum(v) / len(v)) for k, v in quotes.items()]
    return (years, forward, points) if points else None


def listed_implied_vol(
    symbol: str, kind: str, strike: float, expiry: date, *, today: date | None = None, rate: float = 0.02,
) -> dict[str, Any] | None:
    """Yahoo's implied volatility at the warrant's expiry and strike, interpolated, or None.

    Smiles of the two listed expiries around *expiry* (the nearest one if only one side exists) are read in
    total variance against log forward-moneyness (forward from put-call parity), then interpolated in strike
    and time (:func:`interpolate_iv`). *kind* is kept for the caller: the surface uses the out-of-the-money side.
    """
    clock = today or datetime.now(UTC).date()
    try:
        import yfinance as yf

        ticker = yf.Ticker(symbol)
        expiries = sorted(date.fromisoformat(e) for e in (ticker.options or ()))
    except Exception:  # noqa: BLE001 - no listed options (yet), or Yahoo is down
        logger.debug("derivatives: no option expiries for %s", symbol, exc_info=True)
        return None
    expiries = [e for e in expiries if e > clock]
    if not expiries:
        return None
    below = [e for e in expiries if e <= expiry]
    above = [e for e in expiries if e >= expiry]
    chosen = sorted({below[-1] if below else above[0], above[0] if above else below[-1]})
    try:
        spot = float(ticker.fast_info["lastPrice"])
    except Exception:  # noqa: BLE001
        spot = None
    slices = [sl for e in chosen if (sl := _chain_slice(ticker, e, clock, rate, spot)) is not None]
    got = interpolate_iv(slices, (expiry - clock).days / 365.0, strike)
    if got is None:
        return None
    nearest = min(chosen, key=lambda e: abs((e - expiry).days))
    return {
        "implied_vol": got[0], "strike": strike, "expiry": nearest, "extrapolated": got[1],
        "expiries": [e.isoformat() for e in chosen],
    }


def listed_dividend_yield(symbol: str) -> float | None:
    """The underlying's trailing dividend yield as a fraction (Yahoo), or None."""
    try:
        import yfinance as yf

        from app.foundation.providers.yfinance_provider import _dividend_yield_fraction

        value = _dividend_yield_fraction(yf.Ticker(symbol).info or {})
    except Exception:  # noqa: BLE001 - Yahoo down or no such symbol: the stored yield stays
        logger.debug("derivatives: no dividend yield for %s", symbol, exc_info=True)
        return None
    return float(value) if value is not None else None


def listed_dividend_schedule(symbol: str) -> list[tuple[str, float]] | None:
    """Projected cash dividends of the next two years as ``[(iso ex-date, amount)]`` (Yahoo history), or None."""
    try:
        import yfinance as yf

        series = yf.Ticker(symbol).dividends
        history = [(date.fromisoformat(str(idx)[:10]), float(val)) for idx, val in series.items()]
    except Exception:  # noqa: BLE001 - Yahoo down or no such symbol: the stored schedule stays
        logger.debug("derivatives: no dividend history for %s", symbol, exc_info=True)
        return None
    today = datetime.now(UTC).date()
    return [(d.isoformat(), a) for d, a in project_dividends(history, today, today + timedelta(days=730))]


def refresh_dividend_yields(
    db: Session, symbols: set[str], read: Any = listed_dividend_yield, schedule: Any = None,
) -> dict[str, float]:
    """Store the yield (and, if *schedule* reads one, the cash dividends) each underlying's pricing uses.

    A failed read keeps the last stored value; an empty schedule clears the stored one (the payer stopped).
    """
    from app.foundation.settings import get_setting_row, upsert_public_settings

    stored = get_setting_row(db, INPUTS_KEY)
    stored = dict(stored) if isinstance(stored, dict) else {}
    yields = dict(stored.get("dividend_yields") or {})
    for symbol in sorted(symbols):
        value = read(symbol)
        if value is not None and 0.0 <= value <= 0.25:
            yields[symbol.upper()] = round(float(value), 6)
    stored["dividend_yields"] = yields
    if schedule is not None:
        schedules = dict(stored.get("dividend_schedule") or {})
        for symbol in sorted(symbols):
            got = schedule(symbol)
            if got is not None:
                schedules[symbol.upper()] = [[d, round(float(a), 6)] for d, a in got]
        stored["dividend_schedule"] = schedules
    stored.setdefault("foreign_rate", DEFAULT_FOREIGN_RATE)
    upsert_public_settings(db, {INPUTS_KEY: stored})
    return yields


def snapshot_quotes(
    db: Session,
    *,
    today: date | None = None,
    ingest: Any = None,
    listed: Any = listed_implied_vol,
    dividends: Any = listed_dividend_yield,
    schedules: Any = "auto",
) -> dict[str, Any]:
    """Fetch each warrant underlying's bars and keep one quote row per warrant for today.

    ``ingest(symbol, start)`` and ``listed(symbol, kind, strike, expiry)`` are
    injectable for tests. Returns ``{warrants, quotes, listed}``.
    """
    from app.foundation.models.entities import DerivativeQuote, DerivativeTerms, User

    clock = today or datetime.now(UTC).date()
    if ingest is None:
        from app.foundation.data_backbone.ingest import DataIngester

        ingester = DataIngester(db)

        def _ingest(symbol: str, start: str) -> Any:
            return ingester.ingest_bar_prices(symbol, start_date=start)

        ingest = _ingest
    report = {"warrants": 0, "quotes": 0, "listed": 0}
    fetched: set[str] = set()
    held = {t.underlying_symbol for t in db.query(DerivativeTerms).all() if (t.expiry - clock).days >= 0}
    if held and dividends is not None:
        if schedules == "auto":  # only the production read; an injected yield reader means a test
            schedules = listed_dividend_schedule if dividends is listed_dividend_yield else None
        refresh_dividend_yields(db, held, dividends, schedules)
    for (user_id,) in db.query(User.id).all():
        terms_by_isin = {
            t.isin: t for t in db.query(DerivativeTerms).filter(DerivativeTerms.user_id == user_id).all()
        }
        if not terms_by_isin:
            continue
        for row in derivative_positions(db, user_id, today=clock):
            terms = terms_by_isin.get(row["isin"])
            if terms is None or row["price_eur"] is None or (terms.expiry - clock).days < 0:
                continue
            report["warrants"] += 1
            symbol = terms.underlying_symbol
            if symbol not in fetched:
                fetched.add(symbol)
                try:
                    ingest(symbol, (clock - timedelta(days=30)).isoformat())
                except Exception as exc:  # noqa: BLE001 - the quote is kept without a fresh close
                    logger.warning("derivatives: bars for %s failed: %s", symbol, exc)
                    db.rollback()
                # Re-read with the new close.
                row = next(
                    (r for r in derivative_positions(db, user_id, today=clock) if r["isin"] == row["isin"]), row,
                )
            analysis = row.get("analysis") or {}
            read = listed
            if listed is listed_implied_vol and analysis.get("rate") is not None:
                read = partial(listed_implied_vol, rate=float(analysis["rate"]))  # the warrant's own discounting
            got = read(symbol, terms.kind, float(terms.strike), terms.expiry) if read else None
            quote = (
                db.query(DerivativeQuote)
                .filter(DerivativeQuote.isin == row["isin"], DerivativeQuote.day == clock)
                .one_or_none()
            )
            if quote is None:
                quote = DerivativeQuote(isin=row["isin"], day=clock)
                db.add(quote)
            quote.underlying_symbol = symbol
            quote.warrant_price_eur = row["price_eur"]
            quote.underlying_close = analysis.get("spot")
            quote.eur_per_unit = (
                1.0 if terms.strike_currency.upper() == "EUR" else _eur_per_unit(db, terms.strike_currency, clock)
            )
            quote.days_to_expiry = analysis.get("days_to_expiry")
            quote.warrant_iv = analysis.get("implied_vol")
            quote.listed_iv = got["implied_vol"] if got else None
            quote.listed_strike = got["strike"] if got else None
            quote.listed_expiry = got["expiry"] if got else None
            quote.source = "broker+yahoo" if got else "broker"
            report["quotes"] += 1
            report["listed"] += 1 if got else 0
    db.commit()
    return report
