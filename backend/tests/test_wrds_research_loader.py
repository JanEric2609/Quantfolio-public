"""One-off WRDS research extracts: loading, and that the shared kernels consume them.

The CSV rows below are synthetic but follow the real WRDS column layout (OptionMetrics ``opprcd`` / ``vsurfd`` /
``secprd`` / ``distrd`` / ``securd1`` / ``zerocd``; TAQ intraday indicators), including OptionMetrics' quirks
(strike x 1000, negative close = midpoint, put deltas negative, dates as YYYY-MM-DD). Real WRDS sample files should
be dropped through the same loaders by ``scripts/wrds_validation_report.py``.
"""
from __future__ import annotations

import math

import pandas as pd
import pytest

from app.foundation import cost_reference
from app.foundation import derivatives as deriv
from app.foundation.broker_fees import HALF_SPREAD_BPS
from app.foundation.data_engineering.extract_freshness import research_extract_freshness
from app.foundation.data_engineering.wrds_research_loader import (
    KINDS,
    load_wrds_research_extract,
    read_wrds_research,
)
from app.lab.options_lab import om_reference as om


@pytest.fixture()
def panel(tmp_path, monkeypatch):
    monkeypatch.setenv("QUANTFOLIO_PARQUET_PANEL_DIR", str(tmp_path / "panel"))
    return tmp_path


def _csv(tmp_path, name, frame: pd.DataFrame):
    path = tmp_path / f"{name}.csv"
    frame.to_csv(path, index=False)
    return path


SPOT, RATE, VOL, DAY = 100.0, 0.03, 0.25, pd.Timestamp("2025-03-03")


def _load_market(tmp_path, *, with_dividend: bool = True):
    """Quotes priced by OUR american pricer at a known vol, as OptionMetrics rows would deliver them."""
    divs = ((0.1, 0.8),) if with_dividend else ()
    quotes = []
    for expiry in ("2025-04-18", "2025-05-16", "2025-06-20"):
        years = (pd.Timestamp(expiry) - DAY).days / 365.0
        for strike in (85, 90, 95, 100, 105, 110, 115):
            for flag, kind in (("P", "put"), ("C", "call")):
                px = deriv.option_price(kind, "american", SPOT, float(strike), years, RATE, VOL + 0.0004 * (100 - strike), 0.0, divs)
                quotes.append({
                    "secid": 108105, "date": "2025-03-03", "exdate": expiry, "cp_flag": flag,
                    "strike_price": strike * 1000, "best_bid": round(px * 0.995, 4), "best_offer": round(px * 1.005, 4),
                    "impl_volatility": VOL + 0.0004 * (100 - strike), "delta": -50 if flag == "P" else 50,
                    "forward_price": SPOT * math.exp(RATE * years), "optionid": len(quotes),
                })
    assert load_wrds_research_extract("om_quotes", _csv(tmp_path, "q", pd.DataFrame(quotes)), dry_run=False).ok
    assert load_wrds_research_extract("om_prices", _csv(tmp_path, "p", pd.DataFrame(
        {"secid": [108105], "date": ["2025-03-03"], "close": [-SPOT]})), dry_run=False).ok  # negative = midpoint
    assert load_wrds_research_extract("om_zerocurve", _csv(tmp_path, "z", pd.DataFrame(
        {"date": ["2025-03-03"] * 2, "days": [30, 365], "rate": [RATE * 100] * 2})), dry_run=False).ok
    dist = pd.DataFrame({"secid": [108105], "ex_date": ["2025-04-10"], "amount": [0.8], "distr_type": ["1"]})
    if with_dividend:
        assert load_wrds_research_extract("om_distributions", _csv(tmp_path, "d", dist), dry_run=False).ok
    assert load_wrds_research_extract("om_securities", _csv(tmp_path, "s", pd.DataFrame(
        {"secid": [108105], "ticker": ["SPY"], "issue_type": ["%"]})), dry_run=False).ok


def test_a_ticker_listed_under_several_secids_resolves_to_the_one_with_prices(panel):
    assert load_wrds_research_extract("om_prices", _csv(panel, "p", pd.DataFrame(
        {"secid": [109820] * 3, "date": ["2025-03-03", "2025-03-04", "2025-03-05"], "close": [500.0] * 3})),
        dry_run=False).ok
    assert load_wrds_research_extract("om_securities", _csv(panel, "s", pd.DataFrame(
        {"secid": [7571, 7571, 109820, 100155], "ticker": ["SPY"] * 4})), dry_run=False).ok
    assert om.secid_for_ticker("SPY") == 109820  # not the most frequent in the names table, nor the first


def test_loader_normalises_optionmetrics_quirks(panel):
    _load_market(panel)
    quotes = read_wrds_research("om_quotes")
    assert set(quotes["strike"]) == {85.0, 90.0, 95.0, 100.0, 105.0, 110.0, 115.0}  # strike_price / 1000
    assert read_wrds_research("om_prices")["close"].iloc[0] == SPOT  # |negative midpoint flag|
    assert read_wrds_research("om_quotes", secids=[1]).empty


def test_missing_required_column_lists_the_headers_seen(panel):
    path = _csv(panel, "bad", pd.DataFrame({"secid": [1], "date": ["2025-01-02"], "foo": [1]}))
    res = load_wrds_research_extract("om_surface", path)
    assert not res.ok and "missing required column" in (res.error or "") and "foo" in (res.error or "")


def test_dry_run_writes_nothing_and_reports_range(panel):
    path = _csv(panel, "z", pd.DataFrame({"date": ["2025-01-02", "2025-01-03"], "days": [30, 30], "rate": [4.3, 4.31]}))
    res = load_wrds_research_extract("om_zerocurve", path)
    assert res.ok and res.rows_loaded == 2 and (res.first_date, res.last_date) == ("2025-01-02", "2025-01-03")
    assert not (panel / "panel").exists()


def test_taq_needs_unit_and_keeps_unmapped_columns(panel):
    frame = pd.DataFrame({"sym_root": ["spy", "AAPL"], "date": ["2025-01-02"] * 2, "espread_pct_ave": [0.0040, 0.0120],
                          "n_trades": [10, 20]})
    path = _csv(panel, "t", frame)
    assert "spread-unit" in (load_wrds_research_extract("taq_spreads", path).error or "")
    res = load_wrds_research_extract("taq_spreads", path, dry_run=False, spread_unit="pct")
    assert res.ok and res.unmapped_columns == ["n_trades"]
    assert sorted(read_wrds_research("taq_spreads")["symbol"]) == ["AAPL", "SPY"]


def test_taq_maps_the_intraday_indicators_column_names(panel):
    frame = pd.DataFrame({"sym_root": ["SPY"], "date": ["2012-01-03"], "ESpreadPct_SW0": [0.01],
                          "QSpreadPct_TW_m": [0.02], "RSpreadPct_SW0": [0.005], "ESpreadDollar_SW0": [0.02]})
    res = load_wrds_research_extract("taq_spreads", _csv(panel, "t", frame), dry_run=False, spread_unit="pct")
    got = read_wrds_research("taq_spreads")
    assert res.ok and got["effective_spread"].iloc[0] == 0.01 and got["quoted_spread"].iloc[0] == 0.02
    assert got["realized_spread"].iloc[0] == 0.005 and res.unmapped_columns == ["espreaddollar_sw0"]


def test_cost_reference_compares_with_the_shared_half_spread_table(panel):
    frame = pd.DataFrame({"sym_root": ["SPY", "QQQ", "AAPL", "KO"], "date": ["2025-01-02"] * 4,
                          "espread_pct_ave": [0.0040, 0.0060, 0.0300, 0.0400]})  # percent of price
    load_wrds_research_extract("taq_spreads", _csv(panel, "t", frame), dry_run=False, spread_unit="pct")
    out = cost_reference.compare_with_table(["SPY", "QQQ"], ["AAPL", "KO"])
    assert out["sample_window"] == {"first_day": "2025-01-02", "last_day": "2025-01-02"}
    assert out["table_bps"] == HALF_SPREAD_BPS  # the same dict object's values: no second table
    assert out["etf"]["measured_median_bps"] == pytest.approx(0.25)   # 0.005 % / 2 = 0.25 bp
    assert out["stock"]["measured_median_bps"] == pytest.approx(1.75)  # 0.035 % / 2
    assert out["stock"]["table_over_measured"] == pytest.approx(10.0 / 1.75)


def test_cost_comparison_without_a_taq_extract_still_prints_the_table(panel):
    out = cost_reference.compare_with_table(["SPY"], ["AAPL"])
    assert out["table_bps"] == HALF_SPREAD_BPS and "sample_window" not in out
    assert out["etf"]["measured_median_bps"] is None


def test_implied_vol_check_runs_the_shared_pricer_and_recovers_the_vol(panel):
    _load_market(panel)
    secid = om.secid_for_ticker("SPY")
    assert secid == 108105
    res = om.implied_vol_check(secid, style="american")
    assert res["ok"] and res["n"] > 20
    # mids sit within 0.5 % of the model price, so the recovered vol is within ~1 vol point of the listed one
    assert res["median_abs_diff_volpts"] < 1.0


def test_dividend_schedule_feeds_the_pricer_and_uses_only_declared_dividends(panel):
    _load_market(panel)
    dists = read_wrds_research("om_distributions")
    sched = om.dividend_schedule(dists, DAY, pd.Timestamp("2025-05-16"))
    assert len(sched) == 1 and sched[0][1] == 0.8 and 0 < sched[0][0] < 0.11
    dists = dists.assign(declare_date=pd.Timestamp("2025-03-20"))  # declared after the valuation day: invisible then
    assert om.dividend_schedule(dists, DAY, pd.Timestamp("2025-05-16")) == ()


def test_calendar_interpolation_check_uses_derivatives_interpolate_iv(panel):
    _load_market(panel)
    res = om.calendar_interpolation_check(om.secid_for_ticker("SPY"))
    assert res["ok"] and res["n"] > 0
    assert res["median_abs_diff_volpts"] < 1.0  # a flat term structure interpolates almost exactly


def test_put_skew_is_in_the_units_protective_put_takes(panel):
    rows = []
    for day in pd.date_range("2025-03-03", periods=5):
        rows += [
            {"secid": 108105, "date": day.date(), "days": 30, "delta": -25, "cp_flag": "P", "impl_volatility": 0.21},
            {"secid": 108105, "date": day.date(), "days": 30, "delta": 50, "cp_flag": "C", "impl_volatility": 0.17},
        ]
    load_wrds_research_extract("om_surface", _csv(panel, "v", pd.DataFrame(rows)), dry_run=False)
    res = om.put_skew(108105)
    assert res["ok"] and res["protective_put_skew"] == pytest.approx(0.04)

    import numpy as np

    from app.lab.options_lab import protective_put_backtest

    idx = pd.bdate_range("2020-01-01", periods=400)
    prices = pd.Series(100 * np.cumprod(1 + np.full(400, 0.0003)), index=idx)
    vol = pd.Series(0.18, index=idx)
    base = protective_put_backtest(prices, vol, otm=0.05, skew=0.0)
    skewed = protective_put_backtest(prices, vol, otm=0.05, skew=res["protective_put_skew"])
    assert skewed["premium_per_year"] > base["premium_per_year"]


def test_one_off_extracts_show_in_freshness_but_never_stale(panel):
    _load_market(panel)
    report = {e["key"]: e for e in research_extract_freshness(panel / "panel", today=pd.Timestamp("2030-01-01").date())}
    assert set(KINDS) <= set(report)
    assert report["om_quotes"]["newest"] == "2025-03-03" and report["om_quotes"]["stale"] is False
    assert report["taq_spreads"]["stale"] is False and report["taq_spreads"]["rows"] == 0


def test_reloading_a_corrected_file_replaces_the_old_rows_and_a_failure_keeps_them(panel):
    path = panel / "z.csv"
    pd.DataFrame({"date": ["2025-01-02", "2025-01-03"], "days": [30, 30], "rate": [4.3, 4.31]}).to_csv(path, index=False)
    assert load_wrds_research_extract("om_zerocurve", path, dry_run=False).ok
    pd.DataFrame({"date": ["2025-01-02"], "days": [30], "rate": [4.3]}).to_csv(path, index=False)  # corrected: one row fewer
    assert load_wrds_research_extract("om_zerocurve", path, dry_run=False).ok
    assert len(read_wrds_research("om_zerocurve")) == 1
    pd.DataFrame({"date": ["not a date"], "days": [30], "rate": [4.3]}).to_csv(path, index=False)
    assert not load_wrds_research_extract("om_zerocurve", path, dry_run=False).ok
    assert len(read_wrds_research("om_zerocurve")) == 1  # the failed load changed nothing


def test_cost_reference_falls_back_to_quoted_when_effective_is_blank(panel):
    frame = pd.DataFrame({"sym_root": ["SPY"], "date": ["2025-01-02"], "espread_pct_ave": [None], "qspread_pct_ave": [0.01]})
    load_wrds_research_extract("taq_spreads", _csv(panel, "t", frame), dry_run=False, spread_unit="pct")
    assert cost_reference.half_spread_bps_by_symbol()["SPY"] == pytest.approx(0.5)


def test_split_adjusted_contract_is_not_collapsed_into_the_standard_one(panel):
    """A split-adjusted contract (ss_flag 1) shares date, expiry, side and strike with the standard one."""
    rows = pd.DataFrame({
        "secid": [101594, 101594], "date": ["2014-03-03"] * 2, "exdate": ["2014-03-07"] * 2, "cp_flag": ["C", "C"],
        "strike_price": [400000, 400000], "best_bid": [126.05, 124.95], "best_offer": [127.8, 129.05],
        "optionid": [102646466, 102646566], "ss_flag": [0, 1], "am_set_flag": [0, 0],
    })
    res = load_wrds_research_extract("om_quotes", _csv(panel, "a", rows), dry_run=False)
    assert res.ok and res.rows_loaded == 2 and res.duplicate_rows_dropped == 0
    stored = read_wrds_research("om_quotes")
    assert len(stored) == 2 and "am_settlement" in stored.columns  # WRDS' own label am_set_flag is mapped


def test_calendar_check_derives_a_forward_from_parity_when_the_extract_has_none(panel):
    _load_market(panel)
    quotes = read_wrds_research("om_quotes").drop(columns=["forward_price"])
    from app.foundation.data_engineering import wrds_research_loader as ldr

    assert not quotes["strike"].isna().any() and "forward_price" not in quotes.columns
    # reload without the column
    for f in (panel / "panel" / ldr.KINDS["om_quotes"].subdir).glob("*.parquet"):
        f.unlink()
    quotes.to_csv(panel / "nofwd.csv", index=False)
    csv = pd.read_csv(panel / "nofwd.csv")
    csv["strike_price"] = csv["strike"] * 1000
    csv.drop(columns=["strike", "source", "ingested_at"]).to_csv(panel / "nofwd.csv", index=False)
    assert load_wrds_research_extract("om_quotes", panel / "nofwd.csv", dry_run=False).ok
    res = om.calendar_interpolation_check(108105)
    assert res["ok"] and res["forward_from_parity"] is True and res["median_abs_diff_volpts"] < 1.5


def test_a_failure_in_a_later_chunk_writes_nothing_and_keeps_the_earlier_load(panel, monkeypatch):
    from app.foundation.data_engineering import wrds_research_loader as ldr

    path = panel / "z.csv"
    pd.DataFrame({"date": ["2025-01-02", "2025-01-03"], "days": [30, 30], "rate": [4.3, 4.31]}).to_csv(path, index=False)
    assert load_wrds_research_extract("om_zerocurve", path, dry_run=False).ok
    monkeypatch.setattr(ldr, "_CHUNK_ROWS", 1)
    pd.DataFrame({"date": ["2025-02-03", "oops", "2025-02-05"], "days": [30] * 3, "rate": [4.0] * 3}).to_csv(path, index=False)
    assert not load_wrds_research_extract("om_zerocurve", path, dry_run=False).ok
    folder = panel / "panel" / ldr.KINDS["om_zerocurve"].subdir
    assert sorted(p.name for p in folder.iterdir()) == ["z.0000.parquet"]  # no staging leftovers, no partial chunks
    assert len(read_wrds_research("om_zerocurve")) == 2
