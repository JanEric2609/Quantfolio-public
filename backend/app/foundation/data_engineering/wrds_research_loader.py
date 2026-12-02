"""Loaders for the one-off WRDS research extracts that calibrate and validate the shared kernels.

Unlike the IBES / JKP / CCM extracts (which feed live Discover joins and are refreshed on a schedule), these are
pulled once, by hand, from OptionMetrics Ivy DB US and TAQ Intraday Indicators. Nothing in the live app reads
them: they exist so that the kernels the live app already owns are checked against real market data, and so that
constants those kernels hold (the half-spread table in :mod:`app.foundation.broker_fees`, the pricer and smile
interpolation in :mod:`app.foundation.derivatives`, the protective-put replay's skew) can be re-derived from
evidence instead of assumed. The readers are consumed by :mod:`app.foundation.cost_reference` and
:mod:`app.lab.options_lab.om_reference`; what to download is in ``docs/runbooks/wrds-options-taq-extract.md``.

Raw WRDS rows never enter git: CSVs live in the gitignored ``backend/tmp_wrds_extracts/`` and the Parquet partitions
under the panel directory (``QUANTFOLIO_PARQUET_PANEL_DIR``), outside every repository. Only code and our own
aggregate numbers are committed.

One generic loader serves all kinds, driven by :data:`KINDS`. Header names are matched case-insensitively against
the candidate lists, so a WRDS export that spells a column slightly differently still loads; a column no candidate
claims is kept as-is (lower-cased) rather than dropped, and a missing *required* column is an error that lists the
headers it did see.
"""
from __future__ import annotations

import argparse
import logging
import shutil
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pandas as pd

from app.foundation.data_engineering._parquet_combine import read_parquet_partitions
from app.foundation.data_engineering.paths import get_panel_dir

logger = logging.getLogger(__name__)

_CHUNK_ROWS = 200_000

Aliases = dict[str, tuple[str, ...]]


@dataclass(frozen=True)
class ResearchKind:
    key: str
    subdir: str
    label: str
    date_column: str
    keys: tuple[str, ...]
    required: Aliases
    optional: Aliases = field(default_factory=dict)
    numeric: tuple[str, ...] = ()
    dates: tuple[str, ...] = ()
    text: tuple[str, ...] = ()
    post: Callable[[pd.DataFrame], pd.DataFrame] | None = None


def _om_quotes_post(df: pd.DataFrame) -> pd.DataFrame:
    # OptionMetrics stores the strike times 1000.
    df["strike"] = df["strike_price"] / 1000.0
    return df


def _om_prices_post(df: pd.DataFrame) -> pd.DataFrame:
    # A negative close is OptionMetrics' flag for "no trade, bid/ask midpoint": the magnitude is the price.
    df["close"] = df["close"].abs()
    return df


def _taq_post(df: pd.DataFrame) -> pd.DataFrame:
    df["symbol"] = df["symbol"].astype(str).str.strip().str.upper()
    return df


KINDS: dict[str, ResearchKind] = {k.key: k for k in (
    ResearchKind(
        "om_quotes", "om_quotes_pit", "OptionMetrics option prices (opprcd)", "date",
        # optionid and ss_flag are part of the key: a split-adjusted contract (symbol "AAPL7", ss_flag 1) shares
        # date, expiry, side and strike with the standard one but is a different contract with its own quotes.
        ("secid", "date", "optionid", "exdate", "cp_flag", "strike_price", "ss_flag"),
        required={
            "secid": ("secid",), "date": ("date",), "exdate": ("exdate",), "cp_flag": ("cp_flag",),
            "strike_price": ("strike_price",), "best_bid": ("best_bid",), "best_offer": ("best_offer",),
        },
        optional={
            "impl_volatility": ("impl_volatility",), "delta": ("delta",), "gamma": ("gamma",),
            "vega": ("vega",), "theta": ("theta",), "volume": ("volume",), "open_interest": ("open_interest",),
            "forward_price": ("forward_price",), "optionid": ("optionid",), "ss_flag": ("ss_flag",),
            "am_settlement": ("am_settlement", "am_set_flag"), "contract_size": ("contract_size",),
            "exercise_style": ("exercise_style",),
            "last_date": ("last_date",), "symbol": ("symbol",),
        },
        numeric=("strike_price", "best_bid", "best_offer", "impl_volatility", "delta", "gamma", "vega", "theta",
                 "volume", "open_interest", "forward_price", "contract_size"),
        dates=("date", "exdate", "last_date"), text=("cp_flag",), post=_om_quotes_post,
    ),
    ResearchKind(
        "om_surface", "om_surface_pit", "OptionMetrics volatility surface (vsurfd)", "date",
        ("secid", "date", "days", "delta", "cp_flag"),
        required={
            "secid": ("secid",), "date": ("date",), "days": ("days",), "delta": ("delta",),
            "cp_flag": ("cp_flag",), "impl_volatility": ("impl_volatility",),
        },
        optional={
            "impl_strike": ("impl_strike",), "impl_premium": ("impl_premium",), "dispersion": ("dispersion",),
        },
        numeric=("days", "delta", "impl_volatility", "impl_strike", "impl_premium", "dispersion"),
        dates=("date",), text=("cp_flag",),
    ),
    ResearchKind(
        "om_prices", "om_prices_pit", "OptionMetrics underlying prices (secprd)", "date",
        ("secid", "date"),
        required={"secid": ("secid",), "date": ("date",), "close": ("close",)},
        optional={"open": ("open",), "high": ("high",), "low": ("low",), "volume": ("volume",),
                  "return": ("return",), "cfadj": ("cfadj",), "shrout": ("shrout",)},
        numeric=("close", "open", "high", "low", "volume", "return", "cfadj", "shrout"),
        dates=("date",), post=_om_prices_post,
    ),
    ResearchKind(
        "om_distributions", "om_distributions_pit", "OptionMetrics dividends (distrd)", "ex_date",
        ("secid", "ex_date", "distr_type"),
        required={"secid": ("secid",), "ex_date": ("ex_date",), "amount": ("amount",)},
        optional={"distr_type": ("distr_type",), "record_date": ("record_date",),
                  "declare_date": ("declare_date",), "payment_date": ("payment_date",),
                  "adj_factor": ("adj_factor",), "currency": ("currency",)},
        numeric=("amount", "adj_factor"), dates=("ex_date", "record_date", "declare_date", "payment_date"),
        text=("distr_type", "currency"),
    ),
    ResearchKind(
        "om_securities", "om_securities_pit", "OptionMetrics security names (securd1)", "ingested_at",
        ("secid",),
        required={"secid": ("secid",), "ticker": ("ticker",)},
        optional={"cusip": ("cusip",), "issuer": ("issuer",), "issue_type": ("issue_type",),
                  "index_flag": ("index_flag",)},
        text=("ticker", "cusip", "issuer", "issue_type", "index_flag"),
    ),
    ResearchKind(
        "om_zerocurve", "om_zerocurve_pit", "OptionMetrics zero-coupon curve (zerocd)", "date",
        ("date", "days"),
        required={"date": ("date",), "days": ("days",), "rate": ("rate",)},
        numeric=("days", "rate"), dates=("date",),
    ),
    ResearchKind(
        # TAQ Intraday Indicators: one row per symbol-day. WRDS names the spread columns differently per table
        # vintage, so the candidates are broad and everything else is kept as delivered.
        "taq_spreads", "taq_spreads_pit", "TAQ Intraday Indicators (daily spreads)", "date",
        ("symbol", "date"),
        required={
            "symbol": ("sym_root", "symbol", "sym", "ticker", "permno", "cusip"),
            "date": ("date", "dt", "trade_date"),
        },
        optional={
            "effective_spread": ("espreadpct_sw0", "espreadpct_avg0", "espreadpct_vw0",
                                 "espread_pct_ave", "espread_pct_wtd", "espread_pct", "effective_spread_pct",
                                 "effspread_pct", "es_pct", "effective_spread"),
            "quoted_spread": ("qspreadpct_tw_m", "qspreadpct_ew_m", "qspread_pct_ave", "qspread_pct_tw", "qspread_pct", "quoted_spread_pct",
                              "qs_pct", "quoted_spread"),
            "realized_spread": ("rspreadpct_sw0", "rspreadpct_avg0", "rspread_pct_ave", "rspread_pct", "realized_spread_pct", "realized_spread"),
            "price_impact": ("pimpact_pct", "price_impact_pct", "price_impact"),
            "volume": ("vol", "volume", "dvol"),
        },
        numeric=("effective_spread", "quoted_spread", "realized_spread", "price_impact", "volume"),
        dates=("date",), post=_taq_post,
    ),
)}

#: The TAQ spread unit has no header to read it from; the loader stamps what the caller says it exported.
SPREAD_UNITS = ("pct", "fraction", "bps")


@dataclass
class ResearchLoadResult:
    ok: bool
    kind: str = ""
    rows_loaded: int = 0
    first_date: str | None = None
    last_date: str | None = None
    chunks_processed: int = 0
    duplicate_rows_dropped: int = 0
    unmapped_columns: list[str] = field(default_factory=list)
    error: str | None = None


def _normalise(kind: ResearchKind, raw: pd.DataFrame) -> tuple[pd.DataFrame, list[str]] | str:
    by_key: dict[str, object] = {}
    for col in raw.columns:
        by_key.setdefault(str(col).strip().lower(), col)

    rename: dict[object, str] = {}
    claimed: set[object] = set()
    for aliases in (kind.required, kind.optional):
        for target, candidates in aliases.items():
            for candidate in candidates:
                col = by_key.get(candidate)
                if col is not None and col not in claimed:
                    rename[col] = target
                    claimed.add(col)
                    break
    missing = [t for t in kind.required if t not in rename.values()]
    if missing:
        seen = sorted(str(c) for c in raw.columns)
        return f"{kind.key}: missing required column(s) {missing}; the file's headers are {seen}"
    df = raw.rename(columns=rename).copy()
    df.columns = pd.Index([str(c).strip().lower() for c in df.columns])
    unmapped = [c for c in df.columns if c not in kind.required and c not in kind.optional]
    return df, unmapped


def _process_chunk(
    kind: ResearchKind, raw: pd.DataFrame, spread_unit: str | None,
) -> tuple[pd.DataFrame, int, list[str]] | str:
    normalised = _normalise(kind, raw)
    if isinstance(normalised, str):
        return normalised
    df, unmapped = normalised

    for col in kind.dates:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], errors="coerce")
    for col in kind.numeric:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    for col in kind.text:
        if col in df.columns:
            df[col] = df[col].astype("string").str.strip()
    if kind.date_column != "ingested_at" and bool(df[kind.date_column].isna().any()):
        return f"{kind.key}: {int(cast(int, df[kind.date_column].isna().sum()))} row(s) have an unparseable {kind.date_column}; export dates as YYYY-MM-DD"
    if kind.post is not None:
        df = kind.post(df)
    if kind.key == "taq_spreads":
        if spread_unit not in SPREAD_UNITS:
            return f"taq_spreads needs --spread-unit {'|'.join(SPREAD_UNITS)} (the export has no unit header)"
        df["spread_unit"] = spread_unit

    present_keys = [k for k in kind.keys if k in df.columns]
    before = len(df)
    df = df.drop_duplicates(subset=present_keys, keep="last")
    df["source"] = f"wrds_{kind.key}"
    df["ingested_at"] = datetime.now(UTC).replace(tzinfo=None)
    return df.reset_index(drop=True), before - len(df), unmapped


def _iter_chunks(path: Path) -> Iterator[pd.DataFrame]:
    yield from cast(
        Iterator[pd.DataFrame],
        pd.read_csv(path, low_memory=False, chunksize=_CHUNK_ROWS),  # type: ignore[call-overload]
    )


def load_wrds_research_extract(
    kind_key: str, file_path: Path | str, dry_run: bool = True, spread_unit: str | None = None,
) -> ResearchLoadResult:
    """Parse, validate and (unless *dry_run*) write one WRDS research CSV into the Parquet panel.

    A malformed file comes back as ``ok=False`` with the reason, not a traceback. Re-loading a corrected export
    supersedes the earlier rows (later ``ingested_at`` wins on the kind's key).
    """
    kind = KINDS.get(kind_key)
    if kind is None:
        return ResearchLoadResult(ok=False, kind=kind_key, error=f"unknown kind {kind_key!r}; choose from {sorted(KINDS)}")
    path = Path(file_path)
    out_dir = get_panel_dir() / kind.subdir
    safe_stem = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in path.stem) or "extract"
    staging = out_dir / f".{safe_stem}.staging"
    result = ResearchLoadResult(ok=True, kind=kind_key)
    first: pd.Timestamp | None = None
    last: pd.Timestamp | None = None
    unmapped: set[str] = set()
    try:
        for raw in _iter_chunks(path):
            processed = _process_chunk(kind, raw, spread_unit)
            if isinstance(processed, str):
                shutil.rmtree(staging, ignore_errors=True)
                return ResearchLoadResult(ok=False, kind=kind_key, error=processed)
            frame, dupes, extra = processed
            result.rows_loaded += len(frame)
            result.duplicate_rows_dropped += dupes
            unmapped.update(extra)
            if kind.date_column != "ingested_at" and len(frame):
                lo = cast(pd.Timestamp, frame[kind.date_column].min())
                hi = cast(pd.Timestamp, frame[kind.date_column].max())
                first = lo if first is None else min(first, lo)
                last = hi if last is None else max(last, hi)
            if not dry_run:
                staging.mkdir(parents=True, exist_ok=True)
                frame.to_parquet(staging / f"{safe_stem}.{result.chunks_processed:04d}.parquet", index=False)
            result.chunks_processed += 1
    except Exception as exc:
        shutil.rmtree(staging, ignore_errors=True)
        return ResearchLoadResult(ok=False, kind=kind_key, error=f"could not read {path}: {exc}")
    if not dry_run and staging.exists():
        # Success: this file's new partitions replace its earlier ones (same file name = same file), in one step.
        for old in out_dir.glob(f"{safe_stem}.*.parquet"):
            old.unlink()
        for new in sorted(staging.glob("*.parquet")):
            new.replace(out_dir / new.name)
        shutil.rmtree(staging, ignore_errors=True)
    result.first_date = first.date().isoformat() if first is not None else None
    result.last_date = last.date().isoformat() if last is not None else None
    result.unmapped_columns = sorted(unmapped)
    return result


def read_wrds_research(
    kind_key: str,
    *,
    since: pd.Timestamp | str | None = None,
    until: pd.Timestamp | str | None = None,
    secids: list[int] | None = None,
    symbols: list[str] | None = None,
) -> Any:
    """Every loaded partition of one kind as a pandas DataFrame (empty when nothing is loaded).

    Typed ``Any``: these research frames are consumed column-wise by research code, where pandas-stubs' overloads
    add noise and no safety.

    ``since``/``until`` filter on the kind's date column; ``secids`` (OptionMetrics) and ``symbols`` (TAQ) filter
    on the respective key. Later loads win on the kind's key.
    """
    kind = KINDS[kind_key]
    folder = get_panel_dir() / kind.subdir
    paths = sorted(folder.glob("*.parquet")) if folder.exists() else []
    if not paths:
        return pd.DataFrame()
    frame: Any = read_parquet_partitions(paths).sort_values("ingested_at")
    frame = frame.drop_duplicates(subset=[k for k in kind.keys if k in frame.columns], keep="last")
    col = kind.date_column
    if since is not None and col != "ingested_at":
        frame = frame[frame[col] >= pd.Timestamp(since)]
    if until is not None and col != "ingested_at":
        frame = frame[frame[col] <= pd.Timestamp(until)]
    if secids is not None and "secid" in frame.columns:
        frame = frame[frame["secid"].isin(secids)]
    if symbols is not None and "symbol" in frame.columns:
        frame = frame[frame["symbol"].isin([s.upper() for s in symbols])]
    return frame.reset_index(drop=True)


def _main() -> None:
    parser = argparse.ArgumentParser(description="Load a WRDS research CSV (OptionMetrics / TAQ) into the Parquet panel.")
    parser.add_argument("kind", choices=sorted(KINDS))
    parser.add_argument("csv_path")
    parser.add_argument("--apply", action="store_true", help="write the panel (default: dry-run, validate only)")
    parser.add_argument("--spread-unit", choices=SPREAD_UNITS, default=None, help="taq_spreads only")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    res = load_wrds_research_extract(args.kind, args.csv_path, dry_run=not args.apply, spread_unit=args.spread_unit)
    if not res.ok:
        logger.error("FAILED: %s", res.error)
        raise SystemExit(1)
    logger.info("%s %s: %d rows, %s to %s, %d chunk(s)%s", "APPLIED" if args.apply else "DRY-RUN", res.kind,
                res.rows_loaded, res.first_date, res.last_date, res.chunks_processed,
                "" if args.apply else " (pass --apply to write)")
    if res.unmapped_columns:
        logger.info("  kept as delivered (no alias): %s", ", ".join(res.unmapped_columns))
    if res.duplicate_rows_dropped:
        logger.info("  duplicate rows collapsed: %d", res.duplicate_rows_dropped)


if __name__ == "__main__":
    _main()
