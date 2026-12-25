"""Timing backtests of one instrument in EUR, judged against luck.

The old Backtest tab ran a pandas loop on two years of local-currency closes,
traded on the same close that produced the signal, and showed the Sharpe of
whatever the user tried last as if it were evidence. This runs the same rules
through the lab engine and says how much of the result could be luck:

* **Prices in EUR** (``eur_prices``), so a USD listing carries its currency
  risk, as it would in the book.
* **One bar delay.** A signal from the close of day t is traded at the close
  of day t+1; the day that produced the signal never also fills the order.
* **Costs and tax.** Commission and half-spread on every trade, German
  capital-gains tax on every sale (Teilfreistellung by fund type, losses
  offset, Sparer-Pauschbetrag each calendar year) through
  ``quant_lab.engine``. A buy-and-hold book is never sold, so it pays no
  tax here; that deferral is a real advantage of holding, not a bias.
* **Three lines, one window.** The rule, holding the same instrument, and the
  configured benchmark (MSCI World in EUR) start on the same day, after the
  longest look-back of the rule's parameter grid.
* **Luck.** Every run is a trial in the global ledger. The excess over
  holding the same instrument (what timing adds) gets a Deflated Sharpe Ratio
  at the ledger's trial count and at its count of distinct searches (Bailey
  and Lopez de Prado 2014), and the rule's parameter grid gets a Probability
  of Backtest Overfitting (CSCV, Bailey, Borwein, Lopez de Prado and Zhu
  2016). Below DSR 0.95, or with PBO above one half, the verdict is
  "insufficient evidence", whatever the return.
"""
from __future__ import annotations

import json
import hashlib
import math
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Callable, cast

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from app.foundation.lang import num, tr, use_lang
from app.foundation import quant_metrics as qm
from app.foundation.broker_fees import BACKTEST_COMMISSION_BPS, BACKTEST_SLIPPAGE_BPS
from app.foundation.technical import bollinger_series, rsi_series
from app.foundation.tax_calc.jurisdictions.de.teilfreistellung import teilfreistellung_pct_for_fund_class
from app.lab.quant_lab.costs import CostModel
from app.lab.quant_lab.engine import LabBacktestSpec, run_lab_backtest

INDICATOR_VERSION = "technical-v1"  # foundation/technical.py Wilder RSI, population-std Bollinger
INDICATOR_STRATEGIES = frozenset({"rsi_mean_reversion", "bollinger_breakout"})
TRIAL_CONTEXT = "backtest"
DSR_THRESHOLD = 0.95
PBO_THRESHOLD = 0.5
MIN_EVALUATION_YEARS = 3.0
PBO_PARTITIONS = 16
INITIAL_EUR = 10_000.0
from app.foundation.quant_metrics import TRADING_DAYS_PER_YEAR as TRADING_DAYS  # noqa: E402


Signal = Callable[[pd.Series, dict[str, Any]], pd.Series]



LABELS_DE: dict[str, tuple[str, str]] = {
    "buy_hold": ("Kaufen und halten", "Immer investiert. Die Messlatte, die jede Timing-Regel schlagen muss."),
    "trend": ("Über dem gleitenden Durchschnitt", "Investiert, solange der Schlusskurs über seinem N-Tage-Durchschnitt liegt, sonst in Bargeld (Faber 2007)."),
    "sma_cross": ("Kreuzung gleitender Durchschnitte", "Investiert, solange der schnelle Durchschnitt über dem langsamen liegt."),
    "momentum": ("Zeitreihen-Momentum", "Investiert, solange der Kurs über seinem Stand vor N Tagen liegt (Moskowitz, Ooi und Pedersen 2012)."),
    "rsi_mean_reversion": ("RSI-Rückkehr zum Mittelwert", "Kauft, wenn Wilders RSI unter die Überverkauft-Marke fällt, verkauft oberhalb der Überkauft-Marke."),
    "bollinger_breakout": ("Bollinger-Ausbruch", "Kauft bei Schluss über dem oberen Band, verkauft bei Schluss unter dem mittleren Band."),
}

def _hold_state(enter: pd.Series, leave: pd.Series) -> pd.Series:
    """1 from an entry until the next exit, else 0 (exits win on a tie)."""
    state = pd.Series(np.nan, index=enter.index)
    state[enter.fillna(False).astype(bool)] = 1.0
    state[leave.fillna(False).astype(bool)] = 0.0
    return state.ffill().fillna(0.0)


def _mean(close: pd.Series, window: int) -> pd.Series:
    return cast(pd.Series, close.rolling(window).mean())


def _buy_hold(close: pd.Series, _p: dict[str, Any]) -> pd.Series:
    return pd.Series(1.0, index=close.index)


def _trend(close: pd.Series, p: dict[str, Any]) -> pd.Series:
    sma = _mean(close, int(p["window"]))
    return cast(pd.Series, close > sma).astype(float).where(sma.notna(), 0.0)


def _sma_cross(close: pd.Series, p: dict[str, Any]) -> pd.Series:
    fast = _mean(close, int(p["fast"]))
    slow = _mean(close, int(p["slow"]))
    return cast(pd.Series, fast > slow).astype(float).where(slow.notna(), 0.0)


def _momentum(close: pd.Series, p: dict[str, Any]) -> pd.Series:
    past = close.shift(int(p["lookback"]))
    return cast(pd.Series, close > past).astype(float).where(past.notna(), 0.0)


def _rsi_mean_reversion(close: pd.Series, p: dict[str, Any]) -> pd.Series:
    period = int(p["period"])
    rsi = cast(pd.Series, rsi_series(close, period))  # the desk's RSI (foundation/technical.py)
    return _hold_state(cast(pd.Series, rsi < float(p["oversold"])), cast(pd.Series, rsi > float(p["overbought"])))


def _bollinger_breakout(close: pd.Series, p: dict[str, Any]) -> pd.Series:
    window = int(p["window"])
    _lower, mid, upper = bollinger_series(close, window, float(p["width"]))
    return _hold_state(close > upper, close < mid)


@dataclass(frozen=True)
class Strategy:
    label: str
    about: str
    signal: Signal
    defaults: dict[str, float] = field(default_factory=dict)
    grid: tuple[dict[str, float], ...] = ()

    def lookback(self) -> int:
        lengths = [int(v) for params in (self.defaults, *self.grid) for k, v in params.items()
                   if k in ("window", "slow", "lookback", "period")]
        return max(lengths, default=0)


STRATEGIES: dict[str, Strategy] = {
    "buy_hold": Strategy(
        "Buy and hold", "Always invested. The reference every timing rule has to beat.", _buy_hold,
    ),
    "trend": Strategy(
        "Above its moving average",
        "Invested while the close is above its N-day average, in cash otherwise (Faber 2007).",
        _trend, {"window": 200}, tuple({"window": w} for w in (50, 100, 150, 200, 250)),
    ),
    "sma_cross": Strategy(
        "Moving-average crossover",
        "Invested while the fast average is above the slow one.",
        _sma_cross, {"fast": 50, "slow": 200},
        tuple({"fast": f, "slow": s} for f, s in ((10, 50), (20, 100), (50, 150), (50, 200), (100, 200), (20, 200))),
    ),
    "momentum": Strategy(
        "Time-series momentum",
        "Invested while the price is above its level N days ago (Moskowitz, Ooi and Pedersen 2012).",
        _momentum, {"lookback": 252}, tuple({"lookback": n} for n in (63, 126, 189, 252)),
    ),
    "rsi_mean_reversion": Strategy(
        "RSI mean reversion",
        "Buys when Wilder's RSI falls below the oversold level, sells above the overbought level.",
        _rsi_mean_reversion, {"period": 14, "oversold": 30, "overbought": 70},
        tuple({"period": n, "oversold": o, "overbought": 70} for n in (7, 14, 21) for o in (25, 30)),
    ),
    "bollinger_breakout": Strategy(
        "Bollinger breakout",
        "Buys a close above the upper band, sells a close below the middle band.",
        _bollinger_breakout, {"window": 20, "width": 2.0},
        tuple({"window": w, "width": k} for w in (20, 50) for k in (1.5, 2.0, 2.5)),
    ),
}


def strategy_catalog() -> list[dict[str, Any]]:
    return [
        {"key": key, "label": tr(s.label, LABELS_DE[key][0]), "about": tr(s.about, LABELS_DE[key][1]), "defaults": s.defaults, "grid_size": len(s.grid)}
        for key, s in STRATEGIES.items()
    ]


def _clean_params(strategy: Strategy, params: dict[str, Any] | None) -> dict[str, float]:
    out = dict(strategy.defaults)
    for key, value in (params or {}).items():
        if key not in strategy.defaults:
            raise ValueError(f"Unknown parameter {key!r}")
        number = float(value)
        if not math.isfinite(number) or number <= 0 or number > 1000:
            raise ValueError(f"Parameter {key} must be between 0 and 1000")
        out[key] = int(number) if float(strategy.defaults[key]).is_integer() else number
    if "fast" in out and out["fast"] >= out["slow"]:
        raise ValueError("The fast average must be shorter than the slow one")
    return out


def _unit(equity: np.ndarray) -> np.ndarray:
    return 100.0 * equity / equity[0]


def _clean_close(raw: dict[str, float]) -> pd.Series:
    """Closes by date with zero, negative and non-finite prints dropped: one bad bar turns every return into inf/NaN."""
    s = pd.Series(raw, dtype=float).sort_index()
    s.index = pd.to_datetime(s.index)
    keep = pd.Series(np.isfinite(s.to_numpy()) & (s.to_numpy() > 0), index=s.index)
    return cast(pd.Series, s.loc[keep])


def _stats(unit: pd.Series, risk_free: float) -> dict[str, float | None]:
    rets = unit.pct_change().dropna()
    years = len(rets) / TRADING_DAYS
    total = float(unit.iloc[-1] / unit.iloc[0] - 1.0)
    vol = float(rets.std(ddof=1) * math.sqrt(TRADING_DAYS)) if len(rets) > 1 else None
    excess = rets - risk_free / TRADING_DAYS
    sd = float(excess.std(ddof=1)) if len(excess) > 1 else 0.0
    peak = unit.cummax()
    return {
        "total_return": total,
        "cagr": (1.0 + total) ** (1.0 / years) - 1.0 if years >= 1 else None,
        "volatility": vol,
        "sharpe": float(excess.mean() / sd * math.sqrt(TRADING_DAYS)) if sd > 0 else None,
        "max_drawdown": float((unit / peak - 1.0).min()),
    }


def _engine_run(
    prices: pd.Series, position: pd.Series, symbol: str, cost: CostModel, tf_pct: Decimal,
) -> tuple[np.ndarray, float, float, int]:
    """Equity, costs, taxes and trade count for a 0/1 position traded at each date's close."""
    changes = position.where(position.diff().fillna(position) != 0)
    spec = LabBacktestSpec(
        symbols=[symbol], initial_cash=INITIAL_EUR, cost_model=cost,
        teilfreistellung_pct={symbol: tf_pct}, offset_losses=True, annual_allowance=True,
    )
    result = run_lab_backtest(spec, prices.to_frame(symbol), changes.to_frame(symbol))
    return result.equity_curve, result.total_costs_eur, result.total_tax_drag_eur, result.trades


def _grid_active_returns(
    close: pd.Series, strategy: Strategy, start: pd.Timestamp, cost_rate: float,
) -> pd.DataFrame:
    """Daily excess over holding, after costs, of every grid variant (no tax), for PBO."""
    asset = close.pct_change()
    cols = {}
    for i, params in enumerate(strategy.grid):
        traded = strategy.signal(close, params).shift(1)  # traded at the next close
        held = traded.shift(1)  # exposed from the close after the trade
        strat = held * asset - cost_rate * traded.diff().abs()
        cols[i] = (strat - asset).loc[start:].iloc[1:]
    return pd.DataFrame(cols).dropna()


#: A rule that trades at most this often a year is judged on monthly (weekly) net returns, not daily ones (L-E5).
MONTHLY_MAX_TRADES = 12.0
WEEKLY_MAX_TRADES = 52.0


def _judged_excess(
    strat_unit: pd.Series, hold_unit: pd.Series, trades_per_year: float,
) -> tuple[str, int, pd.Series]:
    """The excess over holding at the horizon the rule trades at: (label, periods a year, returns).

    Daily returns of a rule that moves a few times a year add observations without adding decisions.
    """
    if trades_per_year <= MONTHLY_MAX_TRADES:
        label, per_year, freq = "monthly", 12, "ME"
    elif trades_per_year <= WEEKLY_MAX_TRADES:
        label, per_year, freq = "weekly", 52, "W-FRI"
    else:
        return "daily", TRADING_DAYS, (strat_unit.pct_change() - hold_unit.pct_change()).dropna()
    both = pd.concat([strat_unit, hold_unit], axis=1).resample(freq).last().dropna()
    # The first period starts at the series' own first value, not at the first period end.
    first = pd.DataFrame([[strat_unit.iloc[0], hold_unit.iloc[0]]], columns=both.columns)
    if both.index[0] == strat_unit.index[0]:
        # The series starts on a period end: that row is the base already, not a period with no move.
        both = both.iloc[1:]
    ret = pd.concat([first, both]).pct_change().iloc[1:]
    ret.index = both.index
    return label, per_year, (ret.iloc[:, 0] - ret.iloc[:, 1]).dropna()


def _dsr_at(returns: pd.Series, n_trials: int, per_year: int) -> float | None:
    if len(returns) < 3 or float(returns.std(ddof=1)) == 0.0:
        return None
    return float(qm.deflated_sharpe_ratio(returns.tolist(), n_trials=max(1, n_trials), periods_per_year=per_year))


def _verdict(timing: bool, eval_years: float, dsr: float | None, pbo: float | None, n_trials: int) -> tuple[str, str]:
    """The verdict and the sentence that explains it, in the current language."""
    if not timing:
        verdict, why = "reference", tr("Buy and hold is the reference; there is no timing to test.", "Kaufen und halten ist die Referenz; hier gibt es kein Timing zu prüfen.")
    elif eval_years < MIN_EVALUATION_YEARS:
        verdict, why = "too_short", (
            tr(f"{eval_years:.1f} years after the warm-up; below {MIN_EVALUATION_YEARS:.0f} years a timing rule's "
            "excess is mostly noise.", f"{num(eval_years, '.1f')} Jahre nach der Anlaufphase; unter {MIN_EVALUATION_YEARS:.0f} Jahren ist die Überrendite einer Timing-Regel überwiegend Rauschen.")
        )
    elif dsr is not None and dsr >= DSR_THRESHOLD and (pbo is None or pbo <= PBO_THRESHOLD):
        verdict, why = "evidence", tr((
            f"The excess over holding survives {n_trials} trials (DSR {dsr:.2f})"
            + (f" and the parameter choice is unlikely to be overfit (PBO {pbo:.0%})." if pbo is not None else ".")
        ), f"Die Überrendite gegenüber Halten übersteht {n_trials} Versuche (DSR {num(dsr, '.2f')})"
            + (f", und die Parameterwahl ist wahrscheinlich nicht überangepasst (PBO {pbo * 100:.0f} %)." if pbo is not None else "."))
    else:
        reasons = []
        if dsr is None or dsr < DSR_THRESHOLD:
            reasons.append(
                tr(f"the excess over holding is within what {n_trials} tries would produce by luck "
                f"(DSR {dsr:.2f} < {DSR_THRESHOLD})", f"die Überrendite gegenüber Halten liegt in dem, was {n_trials} Versuche per Zufall liefern würden (DSR {num(dsr or 0.0, '.2f')} < {num(DSR_THRESHOLD, '.2f')})") if dsr is not None else tr("the excess over holding has no variance", "die Überrendite gegenüber Halten schwankt gar nicht")
            )
        if pbo is not None and pbo > PBO_THRESHOLD:
            reasons.append(tr(f"the best parameters in-sample usually rank below the median out-of-sample (PBO {pbo:.0%})", f"die besten Parameter in der Stichprobe liegen außerhalb meist unter dem Median (PBO {(pbo or 0.0) * 100:.0f} %)"))
        verdict, why = "insufficient_evidence", tr("Insufficient evidence: ", "Zu wenig Belege: ") + "; ".join(reasons) + "."
    return verdict, why


def run_strategy_backtest(
    db: Session,
    ticker: str,
    strategy_key: str,
    params: dict[str, Any] | None = None,
    *,
    years: int = 10,
    commission_bps: float = BACKTEST_COMMISSION_BPS,
    spread_bps: float = BACKTEST_SLIPPAGE_BPS,
    fund_class: str = "other",
    apply_tax: bool = True,
    record: bool = True,
    trial_context: str = TRIAL_CONTEXT,
) -> dict[str, Any]:
    """Backtest one timing rule on one instrument; see the module docstring."""
    from app.foundation.eur_prices import benchmark_ticker, eur_closes
    from app.foundation.settings import get_risk_free_rate

    if strategy_key not in STRATEGIES:
        raise ValueError(f"Unknown strategy {strategy_key!r}")
    strategy = STRATEGIES[strategy_key]
    chosen = _clean_params(strategy, params)
    symbol = ticker.strip().upper()
    lookback = max(strategy.lookback(), int(max(chosen.values(), default=0)))
    base: dict[str, Any] = {
        "ticker": symbol, "strategy": strategy_key, "label": tr(strategy.label, LABELS_DE[strategy_key][0]), "label_de": LABELS_DE[strategy_key][0], "params": chosen,
        "available": False, "currency": "EUR",
    }

    rate_cache: dict[str, dict[str, float] | None] = {}
    days = int(years * 365.25) + int(lookback * 1.5) + 30
    closes = eur_closes(db, symbol, days=days, rate_cache=rate_cache)
    if len(closes) < lookback + 2 * TRADING_DAYS // 2:
        return {**base, "reason": tr(
            f"Only {len(closes)} days of EUR prices for {symbol}; the rule needs {lookback} days to warm up and a year to judge.",
            f"Nur {len(closes)} Tage Kurse in Euro für {symbol}; die Regel braucht {lookback} Tage Anlauf und ein Jahr zum Beurteilen.",
        )}
    close = _clean_close(closes)
    if len(close) < lookback + 2 * TRADING_DAYS // 2:
        return {**base, "reason": tr(
            f"Only {len(close)} usable EUR prices for {symbol}; the rule needs {lookback} days to warm up and a year to judge.",
            f"Nur {len(close)} nutzbare Kurse in Euro für {symbol}; die Regel braucht {lookback} Tage Anlauf und ein Jahr zum Beurteilen.",
        )}
    start = cast(pd.Timestamp, close.index[min(lookback + 1, len(close) - 1)])
    window = close.loc[start:]

    bench_symbol = benchmark_ticker(db).upper()
    bench_raw = eur_closes(db, bench_symbol, days=days, rate_cache=rate_cache) if bench_symbol != symbol else closes
    bench = _clean_close(bench_raw)
    bench = bench.reindex(window.index.union(bench.index)).ffill(limit=5).reindex(window.index)

    cost = CostModel(commission_bps=commission_bps, spread_bps=spread_bps, apply_tax_drag=apply_tax)
    tf_pct = teilfreistellung_pct_for_fund_class(fund_class)
    position = strategy.signal(close, chosen).shift(1).fillna(0.0).loc[start:]
    eq, costs, taxes, trades = _engine_run(window, position, symbol, cost, tf_pct)
    bh_eq, bh_costs, _bh_tax, _ = _engine_run(window, pd.Series(1.0, index=window.index), symbol, cost, tf_pct)

    strat_unit = pd.Series(_unit(eq), index=window.index)
    hold_unit = pd.Series(_unit(bh_eq), index=window.index)
    bench_ok = bench.notna()
    bench_unit = None
    if bench_ok.iloc[0] and bench_ok.mean() > 0.95:
        filled = bench.ffill()
        bench_unit = 100.0 * filled / filled.iloc[0]

    risk_free = float(get_risk_free_rate(db))
    strat_ret = strat_unit.pct_change().dropna()
    hold_ret = hold_unit.pct_change().dropna()
    eval_years = len(strat_ret) / TRADING_DAYS

    vs_hold = qm.benchmark_regression(strat_ret.tolist(), hold_ret.tolist(), risk_free=risk_free)
    vs_bench: dict[str, Any] | None = None
    if bench_unit is not None:
        b_ret = bench_unit.pct_change().dropna()
        joined = pd.concat([strat_ret, b_ret], axis=1, join="inner").dropna()
        vs_bench = qm.benchmark_regression(joined.iloc[:, 0].tolist(), joined.iloc[:, 1].tolist(), risk_free=risk_free)

    if record:
        key_parts: dict[str, Any] = {
            "t": symbol, "s": strategy_key, "p": chosen, "from": str(start.date()), "to": str(cast(pd.Timestamp, window.index[-1]).date()),
            "c": [commission_bps, spread_bps], "tax": apply_tax, "fc": fund_class,
        }
        if strategy_key in INDICATOR_STRATEGIES:
            # The indicator convention is part of the hypothesis: a signal defined with another RSI/Bollinger
            # is a new trial, not a retry of the old one (shared-core plan, indicator slice).
            key_parts["ind"] = INDICATOR_VERSION
        # trial_ledger.trial_key is VARCHAR(128): the readable key is longer, so store its digest.
        key = hashlib.sha256(json.dumps(key_parts, sort_keys=True).encode()).hexdigest()
        qm.record_trial(db, trial_context, key, {"family": f"{symbol}:{strategy_key}", "source": "quant_lab_backtest"})
        db.commit()
    # ADR 0025: this backtest is selected among the quant-lab backtests only.
    n_trials = qm.resolve_n_trials(db, (trial_context,))
    # Lower bound for display: parameter variants of one symbol x strategy
    # are one search.
    n_eff = qm.n_search_families(db, (trial_context,))

    timing = strategy_key != "buy_hold"
    pbo = None
    grid_size = len(strategy.grid)
    if timing and grid_size >= 2:
        grid = _grid_active_returns(close, strategy, start, (commission_bps + spread_bps) / 10_000.0)
        if len(grid) >= 2 * PBO_PARTITIONS:
            pbo = float(qm.probability_of_backtest_overfitting(grid.values, n_partitions=PBO_PARTITIONS))
    trades_per_year = trades / eval_years if eval_years > 0 else 0.0
    horizon, per_year, judged = _judged_excess(strat_unit, hold_unit, trades_per_year)
    dsr = _dsr_at(judged, n_trials, per_year) if timing else None
    dsr_eff = _dsr_at(judged, n_eff, per_year) if timing else None
    mtrl = (qm.min_track_record_length(judged.tolist(), periods_per_year=per_year)
            if timing and len(judged) > 2 else None)
    sharpe = sharpe_cut = breakeven_bps = None
    if timing and len(judged) > 2 and float(judged.std(ddof=1)) > 0:
        sharpe = float(judged.mean() / judged.std(ddof=1) * math.sqrt(per_year))
        sharpe_cut = qm.sharpe_haircut(sharpe, len(judged) / per_year, n_trials)
        if trades_per_year > 0:
            # Each trade moves the whole position: the one-way cost at which the excess is gone.
            spare = float(judged.mean()) * per_year / trades_per_year * 10_000.0
            breakeven_bps = max(0.0, commission_bps + spread_bps + spare)

    judge = (timing, eval_years, dsr, pbo, n_trials)
    verdict, why = _verdict(*judge)
    # The run is a POST, which composes English (the summary is stored), so the German sentence rides along.
    with use_lang("de"):
        why_de = _verdict(*judge)[1]

    pos_change = position.diff().fillna(position)
    trade_rows = [
        {"date": str(d.date()), "side": "buy" if v > 0 else "sell", "price_eur": round(float(window.loc[d]), 4)}
        for d, v in pos_change[pos_change != 0].items()
    ]
    peak = strat_unit.cummax()
    series = [
        {
            "date": str(d.date()),
            "strategy": round(float(strat_unit.loc[d]), 4),
            "buy_hold": round(float(hold_unit.loc[d]), 4),
            "benchmark": None if bench_unit is None or pd.isna(bench_unit.loc[d]) else round(float(bench_unit.loc[d]), 4),
            "drawdown": round(float(strat_unit.loc[d] / peak.loc[d] - 1.0), 6),
        }
        for d in window.index
    ]
    return {
        **base,
        "available": True,
        "start": str(window.index[0].date()),
        "end": str(window.index[-1].date()),
        "years": round(eval_years, 2),
        "warmup_days": lookback,
        "benchmark": bench_symbol if bench_unit is not None else None,
        "risk_free": risk_free,
        "series": series,
        "trades": trade_rows,
        "stats": {
            "strategy": {**_stats(strat_unit, risk_free), "exposure": float(position.mean()), "trades": trades,
                         "costs_eur": round(costs, 2), "taxes_eur": round(taxes, 2)},
            "buy_hold": {**_stats(hold_unit, risk_free), "exposure": 1.0, "trades": 1, "costs_eur": round(bh_costs, 2),
                         "taxes_eur": 0.0},
            "benchmark": _stats(bench_unit, risk_free) if bench_unit is not None else None,
        },
        "vs_buy_hold": vs_hold,
        "vs_benchmark": vs_bench,
        "evidence": {
            "verdict": verdict,
            "why": why,
            "why_de": why_de,
            "n_trials": n_trials,
            "n_trials_effective": n_eff,
            "dsr": dsr,
            "dsr_effective": dsr_eff,
            "dsr_threshold": DSR_THRESHOLD,
            "pbo": pbo,
            "pbo_threshold": PBO_THRESHOLD,
            "pbo_grid_size": grid_size if timing else 0,
            "min_track_record_years": (
                None if mtrl is None or not math.isfinite(mtrl) else round(mtrl / per_year, 1)
            ),
            "judged_on": horizon,
            "observations": len(judged),
            "window_from": str(start.date()),
            "window_to": str(cast(pd.Timestamp, window.index[-1]).date()),
            "sharpe_excess": sharpe,
            "sharpe_haircut": sharpe_cut,
            "cost_bps": commission_bps + spread_bps,
            "breakeven_cost_bps": breakeven_bps,
        },
        "assumptions": {
            "signal_delay": "A signal from one close is traded at the next close.",
            "costs": f"{commission_bps:g} bp commission + {spread_bps:g} bp half-spread per trade.",
            "tax": (
                f"German capital-gains tax on each sale, {float(tf_pct) * 100:.0f} % Teilfreistellung, losses offset, "
                "EUR 1,000 allowance a year; no Vorabpauschale, church tax or unsold gains."
                if apply_tax else "No tax."
            ),
            "cash": "Uninvested money earns nothing.",
        },
        "estimate": True,
    }
