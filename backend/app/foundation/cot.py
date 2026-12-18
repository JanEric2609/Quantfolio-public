"""CFTC Commitments of Traders: speculators' net position in euro and gold futures. Context only.

Free weekly data (positions as of Tuesday, published Friday). The line is one fact about who holds what: net
position of the speculative group as a share of open interest, and where it stands among the last three years of
weekly readings. It says nothing about what a price will do, nothing in the app reads it back, and a read that
fails is "no reading", never an error.

Euro: *Traders in Financial Futures*, leveraged funds, EURO FX at the CME. Gold: *Disaggregated*, managed money,
gold at COMEX. Both are the futures-only annual files, which carry a header row.
"""
from __future__ import annotations

import csv
import io
import logging
import time
import zipfile
from datetime import date, datetime
from threading import Lock
from typing import Any

import httpx

logger = logging.getLogger(__name__)

_USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
URL = "https://www.cftc.gov/files/dea/history/{kind}_txt_{year}.zip"
REFRESH_SECONDS = 12 * 3600
WINDOW_WEEKS = 156
MIN_WEEKS = 52
_TIMEOUT = 15.0
_MAX_BYTES = 30_000_000

#: key, label, file kind, market-name prefix, long column, short column, group word
INSTRUMENTS: tuple[tuple[str, str, str, str, str, str, str], ...] = (
    ("eur", "Euro", "fut_fin", "EURO FX - CHICAGO MERCANTILE EXCHANGE",
     "Lev_Money_Positions_Long_All", "Lev_Money_Positions_Short_All", "leveraged funds"),
    ("gold", "Gold", "fut_disagg", "GOLD - COMMODITY EXCHANGE INC.",
     "M_Money_Positions_Long_All", "M_Money_Positions_Short_All", "managed money"),
)

_cache: dict[tuple[str, int], tuple[float, str]] = {}
_lock = Lock()


def _parse_day(text: str) -> date | None:
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m_%d_%Y", "%y%m%d"):
        try:
            return datetime.strptime(text.strip(), fmt).date()
        except ValueError:
            continue
    return None


def parse_weeks(text: str, prefix: str, long_col: str, short_col: str) -> list[tuple[date, float]]:
    """``[(report day, net position as a share of open interest)]`` in date order for one market."""
    out: dict[date, float] = {}
    for row in csv.DictReader(io.StringIO(text)):
        row = {(k or "").strip().strip('"'): (v or "").strip().strip('"') for k, v in row.items()}
        if not row.get("Market_and_Exchange_Names", "").startswith(prefix):
            continue
        day = None
        for col in ("Report_Date_as_YYYY-MM-DD", "Report_Date_as_MM_DD_YYYY", "As_of_Date_In_Form_YYMMDD"):
            if row.get(col):
                day = _parse_day(row[col])
                if day:
                    break
        try:
            interest = float(row["Open_Interest_All"].replace(",", ""))
            net = float(row[long_col].replace(",", "")) - float(row[short_col].replace(",", ""))
        except (KeyError, ValueError):
            continue
        if day is not None and interest > 0:
            out[day] = net / interest
    return sorted(out.items())


def _download(kind: str, year: int) -> str:
    """The annual file's text, memoised; ``""`` on any failure (a failure is not cached)."""
    key = (kind, year)
    with _lock:
        hit = _cache.get(key)
        if hit is not None and time.monotonic() - hit[0] < REFRESH_SECONDS:
            return hit[1]
    try:
        # CFTC's CDN turns away unnamed script clients with a 403; a plain browser-style agent is let through.
        with httpx.Client(timeout=_TIMEOUT, follow_redirects=True, headers={"User-Agent": _USER_AGENT}) as client:
            resp = client.get(URL.format(kind=kind, year=year))
            resp.raise_for_status()
        if len(resp.content) > _MAX_BYTES:
            return ""
        with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
            names = [n for n in zf.namelist() if n.lower().endswith(".txt")]
            if not names:
                return ""
            member = zf.getinfo(names[0])
            if member.file_size > 4 * _MAX_BYTES:
                return ""
            text = zf.read(member).decode("latin-1")
    except (httpx.HTTPError, zipfile.BadZipFile, OSError, ValueError) as exc:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        logger.warning("CFTC %s %s unavailable: %s%s", kind, year, type(exc).__name__, f" (HTTP {status})" if status else "")
        return ""
    with _lock:
        _cache[key] = (time.monotonic(), text)
    return text


def reading(weeks: list[tuple[date, float]]) -> dict[str, Any] | None:
    """Latest net share, its rank among the window's weeks, and a word for the side; ``None`` with too little."""
    weeks = weeks[-WINDOW_WEEKS:]
    if len(weeks) < MIN_WEEKS:
        return None
    day, value = weeks[-1]
    rank = sum(1 for _, v in weeks if v <= value) / len(weeks)
    return {"as_of": day.isoformat(), "net_share": round(value, 4), "side": "net long" if value >= 0 else "net short",
            "percentile": round(rank, 3), "weeks": len(weeks)}


def current_readings(today: date | None = None) -> list[dict[str, Any]]:
    """One entry per instrument that could be read: ``{key, label, group, as_of, net_share, side, percentile}``."""
    today = today or date.today()
    out: list[dict[str, Any]] = []
    for key, label, kind, prefix, long_col, short_col, group in INSTRUMENTS:
        weeks: list[tuple[date, float]] = []
        for year in (today.year, today.year - 1, today.year - 2, today.year - 3):
            text = _download(kind, year)
            if not text:
                if year == today.year and today.month > 1:
                    break  # the current file is the one that matters: if it fails, do not wait on three more
                continue
            weeks += parse_weeks(text, prefix, long_col, short_col)
        r = reading(sorted(set(weeks)))
        if r is not None:
            out.append({"key": key, "label": label, "group": group, **r})
    return out


def reset_cache() -> None:
    with _lock:
        _cache.clear()
