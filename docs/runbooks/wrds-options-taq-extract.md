# WRDS: the OptionMetrics and TAQ research extracts

One-off pulls that check and calibrate kernels the app already owns. Nothing live reads them, there is no refresh
schedule, and Settings -> Data shows them as "one-off pull" (age shown, never stale). Do the pulls once, run the
report, and note the numbers in a PR. Loader: `backend/app/foundation/data_engineering/wrds_research_loader.py`.

**Keep the rows out of git.** Save every CSV under `backend/tmp_wrds_extracts/` (gitignored). The loader writes
Parquet under the panel directory (`QUANTFOLIO_PARQUET_PANEL_DIR`), which sits outside both repositories. Only our
own aggregate numbers (the report's output) are pasted into a PR or note. The public repo is on a CV: no WRDS rows,
no screenshots of them.

Access ends when the university's subscription does. Everything below is a one-time pull for that reason.

## What it checks

| Extract | Shared kernel it exercises | Question it answers |
|---|---|---|
| TAQ daily spreads | `broker_fees.HALF_SPREAD_BPS` (read by `trade_check`, `lab/satellite`, `tax_cockpit`) | Are 5 bp (ETF) and 10 bp (stock) right for US names? |
| OptionMetrics quotes, prices, dividends, zero curve | `derivatives.implied_vol` / `option_price` (dividend-aware American tree) | Does our IV agree with a reference model on real quotes? |
| OptionMetrics quotes | `derivatives.interpolate_iv` (the desk's term interpolation) | How wrong is the calendar interpolation when one expiry is missing? |
| OptionMetrics surface | `options_lab.protective_put_backtest(skew=...)` (was a 0 / 3 vol-point guess) | What does a 25-delta put really cost over at-the-money? |

Scope: both datasets are **US only** (Ivy DB Europe is not subscribed). The cost check validates US stocks and the
US index ETFs the desk trades via CFD underlyings; it says nothing about German ETFs on gettex or Trading 212 CFD
quotes. State that wherever a number is cited.

## Pull list

WRDS -> Get Data. For each, output format **comma-delimited text (.csv)**, dates as `YYYY-MM-DD`, then save the
file under `backend/tmp_wrds_extracts/`.

### 1. Security names (tiny; do it first)
OptionMetrics -> Ivy DB US -> **Securities** -> Security Name (`securd1`).
- Search by **ticker**: `SPY QQQ IWM EEM AAPL MSFT KO XOM JPM PG`. Add any other names you hold.
- Variables: `secid, ticker, cusip, issuer, issue_type`.
- Load: `om_securities`. This maps ticker to `secid`; every other OptionMetrics file is keyed on `secid`.

### 2. Option prices (the big one)
OptionMetrics -> Ivy DB US -> **Options** -> Option Prices (`opprcd`).
- Date range: **2024-01-01 to 2025-09-30** (about 20 months; widen later if the report is stable).
- Companies: the `secid`s from step 1 for `SPY` and `QQQ` first. Add `AAPL MSFT KO XOM JPM PG` (dividend payers) as a second file.
- Variables, tick exactly: `secid, date, exdate, cp_flag, strike_price, best_bid, best_offer, impl_volatility, delta, gamma, vega, theta, volume, open_interest, optionid, ss_flag, am_set_flag, exercise_style` (and `forward_price` if the form lists it; the check derives one from put-call parity otherwise).
- Size: one ticker for 20 months is millions of rows. If the form refuses or the file is too big, split by quarter (one CSV per quarter, same variables), or use any days-to-expiry / delta filter it offers (days to expiry <= 200). The loader chunks, so many files are fine; do not sample strikes.
- Load: `om_quotes` (once per file). The form also appends name columns (ticker, cusip, issuer ...); the loader keeps them and they are harmless.

### 3. Underlying prices
Ivy DB US -> **Securities** -> Security Prices (`secprd`). Same `secid`s and date range.
- Variables: `secid, date, close, open, high, low, volume, return, cfadj`.
- Load: `om_prices`. (A negative `close` is OptionMetrics' "no trade, bid/ask midpoint" flag; the loader takes the magnitude.)

### 4. Dividends
Ivy DB US -> **Securities** -> Distribution (`distrd`). Same `secid`s, **2023-01-01 to 2025-12-31** (a year of look-ahead past the quotes).
- Variables: `secid, ex_date, record_date, declare_date, payment_date, amount, distr_type, adj_factor, currency`.
- Load: `om_distributions`. `declare_date` keeps the check free of look-ahead: a dividend declared after the valuation day is not used.

### 5. Zero curve
Ivy DB US -> **Market** -> Zero Curve (`zerocd`). Date range as step 2. Variables: `date, days, rate`.
- Load: `om_zerocurve`. (`rate` is in percent.)

### 6. Volatility surface
Ivy DB US -> **Options** -> Volatility Surface (`vsurfd`). Same `secid`s, **2016-01-01 to 2025-09-30** (the surface is small: a delta grid per day, so a long history is cheap and gives the skew a full cycle).
- Variables: `secid, date, days, delta, cp_flag, impl_volatility, impl_strike, impl_premium, dispersion`. Restrict `days` to `30` (and `91` if offered) and `delta` to `25, 50` (puts -25, calls 50) if the form lets you; otherwise take all.
- Load: `om_surface`.

### 7. TAQ daily spreads
Intraday Indicators by WRDS (subscribed; legacy table, quote dates 1993 to 2014-12-31, one yearly file each, and the subscription may not cover every year).
- Date range: **2010-01-01 to 2013-12-31** (a year the subscription does not cover fails with an authorization error naming that year's file; end the range the year before).
- Symbols: `SPY QQQ IWM EEM AAPL MSFT KO XOM JPM PG` plus ten more US large caps you care about. Daily rows.
- Variables: the symbol and date columns, **every spread column** (effective, quoted, realised, price impact) and volume. The Pct variables are `ESpreadPct_SW0` (effective), `QSpreadPct_TW_m` (quoted) and `RSpreadPct_SW0` (realised); the loader maps those and older spellings and keeps the rest as delivered, and `--apply` prints which columns it kept unmapped.
- Unit: the file has no unit header. Check the WRDS variable description (percent of price, a fraction, or basis points) and pass it as `--spread-unit pct|fraction|bps`.
- Load: `taq_spreads`.

## Load and check

```bash
cd backend
mkdir -p tmp_wrds_extracts            # gitignored
# dry-run first (validates, writes nothing), then --apply
.venv/bin/python -m app.foundation.data_engineering.wrds_research_loader om_securities tmp_wrds_extracts/securities.csv --apply
.venv/bin/python -m app.foundation.data_engineering.wrds_research_loader om_quotes     tmp_wrds_extracts/spy_2024q1.csv --apply
# ... one command per file, kinds: om_quotes om_surface om_prices om_distributions om_securities om_zerocurve taq_spreads
.venv/bin/python -m app.foundation.data_engineering.wrds_research_loader taq_spreads   tmp_wrds_extracts/taq.csv --spread-unit pct --apply

.venv/bin/python scripts/wrds_validation_report.py --ticker SPY --style american
.venv/bin/python scripts/options_lab_report.py --om-ticker SPY      # protective put with the measured skew
```

If a load fails with "missing required column", the message lists the headers the file has: paste that line and the
loader's alias list gets the missing spelling. A failed load writes nothing and leaves the earlier load of that file untouched. Loading a file under the same name replaces its earlier rows; a corrected export under a *different* name only overrides rows with the same key, so re-save a corrected file under its original name.

## Reading the result

- **Costs**: `table_over_measured` far above 1 means the table is conservative for that bucket; far below 1, it understates the cost. A change to `HALF_SPREAD_BPS` is its own PR in `broker_fees.py`, shown with the old number alongside (shared-core plan, decision 30 Nov). Do not copy TAQ numbers into the EU or CFD buckets.
- **Pricer**: median absolute difference in vol points. OptionMetrics uses its own American model, so a small systematic gap by side (puts vs calls) is expected and informative about our dividend handling.
- **Smile**: leave-one-expiry-out error of `interpolate_iv`; extrapolated answers are excluded, not scored.
- **Skew**: `protective_put_skew` is a fraction in the units `protective_put_backtest(skew=...)` takes.
