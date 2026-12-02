"""OptionMetrics evidence for the option kernels (one-off research extract, nothing live reads it).

Every function here calls the shared pricer and smile code in :mod:`app.foundation.derivatives`
(``implied_vol``, ``option_price``, ``interpolate_iv``) rather than carrying a copy, so what is measured is the code
the live pages and the desk use. Three jobs:

* :func:`implied_vol_check` -- feed OptionMetrics' listed mid prices, spot, rate and dividends through our
  ``implied_vol`` and compare with OptionMetrics' own ``impl_volatility``: does the dividend-aware American tree
  agree with a reference model on real quotes?
* :func:`calendar_interpolation_check` -- leave one listed expiry out, rebuild its smile with
  ``interpolate_iv`` from the neighbours, and compare: how wrong is the time interpolation the desk relies on?
* :func:`put_skew` -- the measured put-minus-at-the-money implied-vol gap, in the units
  :func:`~app.lab.options_lab.protective_put.protective_put_backtest` takes as ``skew`` (it was a guess of 0 / 3 vol
  points before), plus :func:`dividend_yield` for its ``dividend_yield`` argument.

Aggregates only leave this module; the rows stay in the panel directory.
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from app.foundation import derivatives as deriv
from app.foundation.data_engineering.wrds_research_loader import read_wrds_research

_YEAR_DAYS = 365.0


def secid_for_ticker(ticker: str) -> int | None:
    """The secid behind *ticker*. The names table lists a ticker under several secids over time (a reused ticker, an
    intraday or NAV series), so prefer the one that has loaded prices, then the most common one."""
    names: Any = read_wrds_research("om_securities")
    if names.empty:
        return None
    hit: Any = names[names["ticker"].str.upper() == ticker.upper()]
    if hit.empty:
        return None
    ids: Any = hit["secid"].astype(int)
    prices: Any = read_wrds_research("om_prices", secids=[int(i) for i in ids.unique()])
    if not prices.empty:
        return int(prices["secid"].value_counts().index[0])
    return int(ids.value_counts().index[0])


def _rate_on(zero: Any, day: pd.Timestamp, days: float) -> float:
    """Continuously compounded risk-free rate for *days*, from OptionMetrics' zero curve (percent)."""
    curve: Any = zero[zero["date"] == day].sort_values("days")
    if curve.empty:
        prior = zero[zero["date"] <= day]
        if prior.empty:
            return 0.0
        curve = prior[prior["date"] == prior["date"].max()].sort_values("days")
    return float(np.interp(days, curve["days"].to_numpy(float), curve["rate"].to_numpy(float))) / 100.0


def dividend_schedule(dists: Any, day: pd.Timestamp, expiry: pd.Timestamp) -> deriv.Dividends:
    """Cash dividends strictly after *day* and up to *expiry*, as ``((years, amount), ...)`` for the pricer.

    Uses only ex-dates already declared by *day* when ``declare_date`` is present (no look-ahead); otherwise every
    ex-date in the window, which is exact in hindsight and says so in the report.
    """
    if dists.empty:
        return ()
    rows = dists[(dists["ex_date"] > day) & (dists["ex_date"] <= expiry) & (dists["amount"] > 0)]
    if "declare_date" in rows.columns and bool(dists["declare_date"].notna().any()):
        rows = rows[rows["declare_date"].isna() | (rows["declare_date"] <= day)]
    return tuple((float((r.ex_date - day).days) / _YEAR_DAYS, float(r.amount)) for r in rows.itertuples())


def dividend_yield(dists: Any, prices: Any, *, year: int | None = None) -> float | None:
    """Trailing cash yield over a calendar year (the whole span if *year* is None): the ``dividend_yield`` input."""
    if dists.empty or prices.empty:
        return None
    d = dists[dists["amount"] > 0]
    p = prices
    if year is not None:
        d = d[d["ex_date"].dt.year == year]
        p = p[p["date"].dt.year == year]
        years = 1.0
    else:
        years = max((p["date"].max() - p["date"].min()).days / _YEAR_DAYS, 1e-9)
    if p.empty:
        return None
    return float(d["amount"].sum() / years / p["close"].mean())


def _liquid(quotes: Any) -> Any:
    q = quotes[(quotes["best_bid"] > 0) & (quotes["best_offer"] >= quotes["best_bid"])].copy()
    if "ss_flag" in q.columns:  # standard settlement only: adjusted contracts ("AAPL7") have another deliverable
        q = q[q["ss_flag"].fillna(0) == 0]
    q["mid"] = 0.5 * (q["best_bid"] + q["best_offer"])
    # A wide market says nothing about the model: keep spreads under 10 % of the mid.
    return q[(q["best_offer"] - q["best_bid"]) <= 0.10 * q["mid"]]


def _with_forward(q: Any) -> Any:
    """The listed forward price, or (when the extract has none) one per day and expiry from put-call parity.

    Parity at the strike where call and put mids are closest: F = K + (C - P), with the discount factor taken as 1
    (error about r * T of the forward, under 0.5 % for the expiries this check uses). Flagged by the caller's
    ``forward_from_parity`` field.
    """
    if "forward_price" in q.columns and bool(q["forward_price"].notna().any()):
        return q
    out = q.copy()
    out["forward_price"] = float("nan")
    for (_day, _exp), g in out.groupby(["date", "exdate"]):
        calls = g[g["cp_flag"].str.upper() == "C"].set_index("strike")["mid"]
        puts = g[g["cp_flag"].str.upper() == "P"].set_index("strike")["mid"]
        both = calls.index.intersection(puts.index)
        if len(both) < 3:
            continue
        diff = (calls[both] - puts[both])
        k = diff.abs().idxmin()
        out.loc[g.index, "forward_price"] = float(k + diff[k])
    return out


def implied_vol_check(
    secid: int, *, style: str = "american", max_rows: int = 5000, seed: int = 0,
) -> dict[str, Any]:
    """Our ``implied_vol`` from the listed mid against OptionMetrics' ``impl_volatility`` (vol points)."""
    quotes: Any = read_wrds_research("om_quotes", secids=[secid])
    prices: Any = read_wrds_research("om_prices", secids=[secid])
    dists: Any = read_wrds_research("om_distributions", secids=[secid])
    zero: Any = read_wrds_research("om_zerocurve")
    if quotes.empty or prices.empty or "impl_volatility" not in quotes.columns:
        return {"ok": False, "reason": "need om_quotes (with impl_volatility), om_prices and om_zerocurve loaded"}
    q: Any = _liquid(quotes).dropna(subset=["impl_volatility", "strike"])
    q = q[q["impl_volatility"] > 0]
    if len(q) > max_rows:
        q = q.sample(max_rows, random_state=seed)
    spot = prices.set_index("date")["close"]
    errs: list[dict[str, float]] = []
    for r in q.itertuples():
        s = spot.get(r.date)
        years = (r.exdate - r.date).days / _YEAR_DAYS
        if s is None or years <= 0.0:
            continue
        kind = "call" if str(r.cp_flag).upper().startswith("C") else "put"
        rate = _rate_on(zero, r.date, years * _YEAR_DAYS) if not zero.empty else 0.0
        divs = dividend_schedule(dists, r.date, r.exdate)
        ours = deriv.implied_vol(float(r.mid), kind, style, float(s), float(r.strike), years, rate, 0.0, divs or None)
        if ours is None:
            continue
        errs.append({"diff": (ours - float(r.impl_volatility)) * 100.0, "moneyness": float(r.strike) / float(s),
                     "days": years * _YEAR_DAYS, "put": float(kind == "put")})
    if not errs:
        return {"ok": False, "reason": "no quote produced an implied volatility"}
    frame: Any = pd.DataFrame(errs)
    return {
        "ok": True, "style": style, "n": len(frame),
        "median_diff_volpts": float(frame["diff"].median()),
        "median_abs_diff_volpts": float(frame["diff"].abs().median()),
        "p90_abs_diff_volpts": float(frame["diff"].abs().quantile(0.9)),
        "by_side_median_diff": {"put": float(frame[frame["put"] == 1]["diff"].median()),
                                "call": float(frame[frame["put"] == 0]["diff"].median())},
        "dividends_known_in_hindsight": "declare_date" not in dists.columns or not bool(dists["declare_date"].notna().any()),
        "estimate": True,
    }


def calendar_interpolation_check(secid: int, *, max_days: int = 200) -> dict[str, Any]:
    """Leave one expiry out of a day's listed smiles and rebuild it with ``interpolate_iv`` (vol points)."""
    quotes: Any = read_wrds_research("om_quotes", secids=[secid])
    if quotes.empty:
        return {"ok": False, "reason": "need om_quotes loaded"}
    q: Any = _liquid(quotes).dropna(subset=["impl_volatility"])
    q = q[q["impl_volatility"] > 0]
    q = _with_forward(q)
    q = q.dropna(subset=["forward_price"])
    q = q[q["cp_flag"].str.upper() == "P"]  # one side per strike: no put/call mixing
    errs: list[float] = []
    day: Any
    exp: Any
    for day, day_q in q.groupby("date"):
        slices: dict[pd.Timestamp, tuple[float, float, list[tuple[float, float]]]] = {}
        for exp, g in day_q.groupby("exdate"):
            t = (exp - day).days / _YEAR_DAYS
            if 0 < t * _YEAR_DAYS <= max_days and len(g) >= 5:
                slices[exp] = (t, float(g["forward_price"].median()), list(zip(g["strike"], g["impl_volatility"], strict=True)))
        expiries = sorted(slices)
        for i in range(1, len(expiries) - 1):
            t, _fwd, quotes_i = slices[expiries[i]]
            others = [slices[e] for j, e in enumerate(expiries) if j != i]
            for strike, iv in quotes_i:
                got = deriv.interpolate_iv(others, t, float(strike))
                if got is not None and not got[1]:  # an extrapolated answer is a guess, flagged, not scored
                    errs.append((got[0] - float(iv)) * 100.0)
    if not errs:
        return {"ok": False, "reason": "no day had three or more listed expiries with usable smiles"}
    arr = np.asarray(errs)
    return {"ok": True, "n": int(arr.size), "forward_from_parity": "forward_price" not in quotes.columns
            or not bool(quotes["forward_price"].notna().any()), "median_diff_volpts": float(np.median(arr)),
            "median_abs_diff_volpts": float(np.median(np.abs(arr))),
            "p90_abs_diff_volpts": float(np.quantile(np.abs(arr), 0.9)), "estimate": True}


def put_skew(
    secid: int, *, days: int = 30, put_delta: int = 25, atm_delta: int = 50,
    since: str | None = None, until: str | None = None,
) -> dict[str, Any]:
    """Median (IV of the *put_delta* put minus IV of the *atm_delta* call) at *days*, as a fraction.

    This is the number to hand to ``protective_put_backtest(skew=...)``: that function adds it to the ATM-like
    series (VIX / 100) before pricing an out-of-the-money put. OptionMetrics' surface is on a fixed delta grid, so
    no strike interpolation is involved.
    """
    surf: Any = read_wrds_research("om_surface", since=since, until=until, secids=[secid])
    if surf.empty:
        return {"ok": False, "reason": "om_surface not loaded for this secid"}
    s: Any = surf[surf["days"] == days].copy()
    s["adelta"] = s["delta"].abs()
    put = s[(s["cp_flag"].str.upper() == "P") & (s["adelta"] == put_delta)].set_index("date")["impl_volatility"]
    atm = s[(s["cp_flag"].str.upper() == "C") & (s["adelta"] == atm_delta)].set_index("date")["impl_volatility"]
    gap = (put - atm).dropna()
    if gap.empty:
        return {"ok": False, "reason": f"no day has both a {put_delta}-delta put and a {atm_delta}-delta call at {days} days"}
    return {"ok": True, "days": days, "put_delta": put_delta, "n_days": len(gap),
            "first_day": str(gap.index.min().date()), "last_day": str(gap.index.max().date()),
            "skew_median": float(gap.median()), "skew_mean": float(gap.mean()),
            "skew_p10": float(gap.quantile(0.1)), "skew_p90": float(gap.quantile(0.9)),
            "protective_put_skew": float(gap.median()), "estimate": True}
