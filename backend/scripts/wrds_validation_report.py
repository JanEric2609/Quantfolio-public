"""Print the aggregates that check the shared kernels against the one-off WRDS extracts.

    .venv/bin/python scripts/wrds_validation_report.py --ticker SPY [--etf SPY QQQ ...] [--stock AAPL MSFT ...]

Reads only what the loaders (``app.foundation.data_engineering.wrds_research_loader``) have put in the panel
directory and prints our own aggregate numbers: safe to paste into a PR or a note, unlike the rows. Each section
says which shared kernel it exercised, so a result points at the one place to change.
"""
from __future__ import annotations

import argparse
import json

from app.foundation.cost_reference import compare_with_table
from app.lab.options_lab.om_reference import (
    calendar_interpolation_check,
    implied_vol_check,
    put_skew,
    secid_for_ticker,
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ticker", default="SPY", help="underlying for the option checks (needs om_securities)")
    parser.add_argument("--style", default="american", choices=["american", "european"])
    parser.add_argument("--etf", nargs="*", default=["SPY", "QQQ", "IWM", "EEM"])
    parser.add_argument("--stock", nargs="*", default=["AAPL", "MSFT", "KO", "XOM", "JPM"])
    args = parser.parse_args()

    print("== costs: TAQ half-spread vs broker_fees.HALF_SPREAD_BPS ==")
    print(json.dumps(compare_with_table(args.etf, args.stock), indent=1))

    secid = secid_for_ticker(args.ticker)
    if secid is None:
        print(f"== options: no secid for {args.ticker}; load om_securities first ==")
        return
    print(f"== pricer: derivatives.implied_vol vs OptionMetrics impl_volatility ({args.ticker}) ==")
    print(json.dumps(implied_vol_check(secid, style=args.style), indent=1))
    print("== smile: derivatives.interpolate_iv, leave-one-expiry-out ==")
    print(json.dumps(calendar_interpolation_check(secid), indent=1))
    print("== skew for options_lab.protective_put_backtest(skew=...) ==")
    print(json.dumps(put_skew(secid), indent=1))


if __name__ == "__main__":
    main()
