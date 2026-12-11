# Shared core: one calculation, one implementation

Status: 2026-11-30. Governed by [ADR 0003](adr/0003-quant-metrics-conventions.md) (amendment 2026-11-30). Plan and duplication map: the architecture note kept with the project files; this page is what stays true in the code.

A number that appears on two pages must come from one function. Before this work the same Sharpe, drawdown, RSI or fee was written several times, with small differences, so two pages could disagree on the same quantity. Each calculation now has one owner; everything else calls it.

## Who owns what

| Calculation | Owner | Convention |
|---|---|---|
| Returns metrics: annualised volatility, Sharpe, Sortino, CVaR, beta, tracking error, drawdown | `foundation/quant_metrics.py` | Annualised with `std(ddof=1) * sqrt(periods)`. `TRADING_DAYS_PER_YEAR` (252) is the one daily constant; `discover/pipeline.py` and `quant_mc/projection.py` still hold their own literal 252. |
| Drawdown | `quant_metrics.drawdown_from_values`, `current_drawdown`, `max_drawdown` | A **negative fraction** (-0.25 = 25 % below the peak). A wipeout is -1.0, a zero value is kept, not dropped. A caller that wants a positive "depth" negates locally. |
| Engine metrics | `decision/engine/metrics.py` | Only re-exports 14 functions from `quant_metrics`; it adds nothing. |
| RSI, Bollinger bands, EMA, ATR | `foundation/technical.py` | Wilder RSI, population-std Bollinger. The event desk, the lab replays and the report backtest all import it. Series forms: `rsi_series`, `bollinger_series`. |
| Order fees | `foundation/broker_fees.py` | One price list per broker (Scalable flat fee and Prime-ETF exemption, DKB tiers, Trading 212 FX fee). |
| Half-spread | `foundation/broker_fees.HALF_SPREAD_BPS` | ETF 5 bp, single stock 10 bp, one table read by the paper-trade check, the satellite study and the tax-cockpit harvest. Re-check against Trading 212 spreads. |
| Default backtest cost | `broker_fees.BACKTEST_COMMISSION_BPS` (10) and `BACKTEST_SLIPPAGE_BPS` (5) | Read by `quant_lab` `CostModel`, `strategy_backtest`, `foundation/backtest_strategy`, the vectorbt harness and the backtest API request defaults. |

## Rules for new code

1. Need one of the calculations above? Import it. Do not write a variant. If the variant is deliberate (a different convention, such as log returns), name it for what it is and say why in the docstring.
2. A convention change goes in the kernel, with a golden test. If a trial's identity depends on it, bump the version in the trial key (the indicator version `technical-v1` in `strategy_backtest` does this) so old and new results are counted as different trials for the deflated Sharpe.
3. `lab/algo_lab` must not import `foundation` (it would close a package import cycle); it keeps a self-contained EMA with a comment saying so.
4. The CI ledger `backend/scripts/check_duplicate_kernels.py` fails on a new function named like a kernel (`max_drawdown`, `sharpe_ratio`, `rsi`, `ema`, `atr`, `bollinger`, `cagr` ...) outside its owner, and on an inline `sqrt(252)` / `sqrt(TRADING_DAYS)`. The count only shrinks: regenerate the golden (`--regenerate`) after removing copies, never to add one.

## Known copies left (the ledger's golden)

18 copies remain and are listed in `backend/scripts/duplicate_kernels_golden.json`: three thin `max_drawdown` wrappers (`advisor/promotion.py`, `ranking_replay/panels.py`, `lab/tier_b.py`), a `cagr` in `lab/tier_b.py`, and inline `sqrt(252)` annualisations in `ladder.py`, `backtest_strategy.py`, `etf_lookup.py`, `quant.py`, `forward_lab/service.py`, `strategy_backtest.py`, `ranking_replay/panels.py` and `shock_ride_replay.py`. The four function copies (the `max_drawdown` wrappers and `cagr`) compute the same formula and differ only in what they return for a too-short series (None, NaN or 0). The `sqrt(252)` entries are inline annualisations of unrelated quantities (tracking error, rolling volatility, a VIX-to-daily threshold, a risk-score penalty), not competing conventions. All were left alone; they move to the kernel when the page touching them is next changed.

## Not consolidated, on purpose

- FX: `ecb_fx` (dated ECB rate for tax and ledger conversions), `fx_rates` (dated valuation), `eur_prices` (EUR series and benchmark) and `fx_cvt` (live spot) already layer by purpose and do not compete. The open FX issue is data, not code (an empty `fx_rates` table in production).
- Option pricing: the one real duplicate (the European Black-Scholes benchmark in `quant_mc/greeks.py` against the live pricer in `derivatives.py`) is folded into the dividend-aware pricing work.
- Paper fills (since 11 Dec 2026): a paper trade pays the broker fee and half the spread (`decision/paper_portfolio.fill_spread_bps`, the `broker_fees.HALF_SPREAD_BPS` table; setting `paper_fill_spread_enabled`). `trade_check` still measures excess return close to close, so the spread is not counted twice. Trades before that day have `spread_bps` NULL; `scripts/paper_spread_impact.py` gives the before/after numbers.

## Other changes of 2026-11-30

- **Maths review fixes:** `holm_bonferroni` treats NaN/None p-values as 1.0 (they used to become 0.0 and fail open); `_cap_weights` no longer divides by zero; the protective-put replay takes an optional dividend yield (default 0, results unchanged); the llm_portfolio rules read closes without the live intraday quote.
- **Tax cockpit harvest:** the order fee comes from the shared DKB tiers, and the half-spread is carried per holding (ETF in the ETF universe 5 bp, anything else 10 bp), so a single stock near break-even is still rejected by its own cost rule.
- **Strong-day replay:** `backend/scripts/strong_day_replay.py` replays the pre-stated "strong day, follow it" CFD rule, long and short, on the saved SPY/QQQ 30-minute bars from `desk_replay.py --dump`. Research only: no database, no network, no app code.
