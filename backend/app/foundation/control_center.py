"""Control Center "Needs attention" list.

One place that turns scattered health signals into a short, actionable list:
a dead worker, settings waiting for a worker restart, failing connections,
stale research extracts, an expiring NV certificate, and settings whose value
silently does nothing. Each item links to the page that fixes it.

Only reads state other code already records; never probes a network service.
The daily self-check (``foundation.self_check``) sends the error and warning
items of this same list to Telegram, so a new check belongs here.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
from dataclasses import asdict, dataclass
from pathlib import Path
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Literal

from sqlalchemy import func, text
from sqlalchemy.orm import Session

from app.foundation.models.entities import (
    ApiKey,
    AppSetting,
    DkbSyncLog,
    JobRun,
    ProviderHealth,
    TelegramAccount,
    User,
)
from app.foundation.settings import get_connection_tests, get_public_settings, get_setting_row
from app.foundation.settings_catalog import CATALOG, CONNECTIONS, PAGE_PATHS

logger = logging.getLogger(__name__)

Severity = Literal["error", "warning", "info"]
_SEVERITY_ORDER = {"error": 0, "warning": 1, "info": 2}

# Provider-health rows older than this describe a probe nobody re-ran; showing
# them as current problems was one source of the old page's stale data.
PROVIDER_HEALTH_MAX_AGE = timedelta(days=7)
NV_WARN_DAYS = 60
DKB_SYNC_STALE_DAYS = 30
ALPHACRAFTER_MIN_BASKET = 30
# Written by infra/scripts/backup-db.sh after every nightly run.
BACKUP_STATUS_FILE = os.environ.get("QUANTFOLIO_BACKUP_STATUS", "/var/lib/quantfolio-backup/status.json")
BACKUP_MAX_AGE = timedelta(hours=36)
# Written monthly by infra/scripts/restore-test.sh, which runs on the Proxmox host.
RESTORE_TEST_STATUS_FILE = os.environ.get(
    "QUANTFOLIO_RESTORE_TEST_STATUS", "/var/lib/quantfolio-backup/restore-test.json"
)
RESTORE_TEST_MAX_AGE = timedelta(days=40)
# Business days without a new close before a price counts as stale (a long
# weekend plus one late provider is three).
PRICE_STALE_BUSINESS_DAYS = 4
PRICE_BENCHMARK = "EUNL.DE"
# The evidence gate regrades weekly (Sunday 05:30 UTC).
EVIDENCE_GATE_MAX_AGE = timedelta(days=10)
JOB_STUCK_AFTER = timedelta(hours=6)
JOB_OVERDUE_AFTER = timedelta(hours=2)
DISK_WARN_FREE = 0.10
DISK_ERROR_FREE = 0.05


@dataclass
class AttentionItem:
    id: str
    severity: Severity
    title: str
    detail: str
    href: str
    action: str


def _page(group: str, connection: str | None = None) -> str:
    href = f"/settings/{PAGE_PATHS[group]}"
    return f"{href}?connection={connection}" if connection else href


def _payload(raw: str | None) -> dict[str, Any]:
    try:
        value = json.loads(raw or "{}")
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def _parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def worker_heartbeat(db: Session) -> dict[str, Any] | None:
    from app.foundation.jobs import WORKER_HEARTBEAT_KEY

    beat = get_setting_row(db, WORKER_HEARTBEAT_KEY)
    return beat if isinstance(beat, dict) else None


def pending_restart_keys(db: Session, heartbeat: dict[str, Any] | None) -> list[str]:
    """``needs_worker_restart`` settings saved after the running worker started."""
    started = _parse_dt(heartbeat.get("started_at")) if heartbeat else None
    if started is None:
        return []
    keys = [key for key, entry in CATALOG.items() if entry.status == "needs_worker_restart"]
    rows = db.query(AppSetting.key, AppSetting.updated_at).filter(AppSetting.key.in_(keys)).all()
    pending = []
    for key, updated_at in rows:
        if updated_at is None:
            continue
        updated = updated_at if updated_at.tzinfo else updated_at.replace(tzinfo=UTC)
        if updated > started:
            pending.append(key)
    return sorted(pending)


def attention_items(db: Session, *, today: date | None = None) -> list[dict[str, Any]]:
    now = datetime.now(UTC)
    clock = today or now.date()
    settings = get_public_settings(db)
    items: list[AttentionItem] = []

    heartbeat = worker_heartbeat(db)
    _worker_items(db, heartbeat, now, items)
    _connection_items(db, now, items)
    _job_items(db, heartbeat, items)
    _extract_items(clock, items)
    _dkb_items(db, now, items)
    _scalable_items(db, settings, items)
    _trading212_items(db, settings, items)
    _setting_items(settings, clock, items)
    _tax_table_items(clock, items)
    _backup_items(db, now, items)
    _restore_test_items(now, items)
    _price_items(db, now, items)
    _cross_check_items(db, now, items)
    _sentiment_items(db, now, items)
    _evidence_gate_items(db, now, items)
    _stuck_job_items(db, heartbeat, now, items)
    _disk_items(items)
    _error_items(db, now, items)
    _telegram_items(db, items)
    _database_role_items(db, items)
    _alert_budget_items(db, now, items)
    _derivative_items(db, clock, items)
    _desk_items(db, now, items)

    items.sort(key=lambda item: _SEVERITY_ORDER[item.severity])
    return [asdict(item) for item in items]


#: The desk's trading-window start (``decision/desk/limits.py``: 08:05 Berlin); foundation may not
#: import the desk, so it is repeated here and pinned equal by a test.
DESK_WINDOW_START = time(8, 5)


REPO_WRAPPER = Path(__file__).resolve().parents[3] / "infra" / "scalable" / "quantfolio-sc-ro"


def _wrapper_outdated(settings: dict[str, Any]) -> bool:
    """The installed sc wrapper differs from the repo's. Skipped when either file is missing or unreadable.
    Never runs sc."""
    installed = Path(str(settings.get("scalable_wrapper_path") or "/usr/local/libexec/quantfolio-sc-ro"))
    try:
        return hashlib.sha256(installed.read_bytes()).digest() != hashlib.sha256(REPO_WRAPPER.read_bytes()).digest()
    except OSError:
        return False


def _desk_items(db: Session, now: datetime, items: list[AttentionItem]) -> None:
    """The paper derivatives desk (ADR 0027): halt, ledger chain, wrapper, quotes, external trades, calendar."""
    from datetime import timedelta
    from zoneinfo import ZoneInfo

    from app.foundation.desk_chain import verify_chain_cached
    from app.foundation.models.entities import DeskEvent, DeskPosition
    from app.foundation.settings import get_setting_row

    try:
        halt = get_setting_row(db, "desk_halt_json") or {}
        health = get_setting_row(db, "desk_health_json") or {}
        href = "/desk"
        if isinstance(halt, dict) and halt.get("halted"):
            items.append(AttentionItem("desk-halted", "warning", "Desk halted",
                                       f"Reason: {halt.get('reason') or 'none given'}. Resume it on the Desk page.",
                                       href, "Open the desk"))
        if db.query(DeskEvent.id).first() is not None:
            ok, bad = verify_chain_cached(db)
            if not ok:
                items.append(AttentionItem("desk-chain-broken", "error", "Desk ledger chain is broken",
                                           f"The hash chain fails at event {bad}: a row was changed or removed.",
                                           href, "Open the desk"))
        if isinstance(health, dict) and health.get("wrapper_outdated"):
            items.append(AttentionItem("desk-wrapper", "warning", "Scalable wrapper lacks the desk reads",
                                       "Run infra/scalable/install.sh as root so the wrapper allows quote, "
                                       "derivatives search, chart and security-news.", href, "Open the desk"))
        if _wrapper_outdated(get_public_settings(db)) and not (isinstance(health, dict) and health.get("wrapper_outdated")):
            items.append(AttentionItem("desk-wrapper-file", "error", "sc wrapper out of date",
                                       "Run infra/scalable/install.sh as root: the installed wrapper differs from the "
                                       "one in the repo and may lack the desk reads.", href, "Open the desk"))
        if isinstance(health, dict) and health.get("last_error") and not health.get("wrapper_outdated"):
            items.append(AttentionItem("desk-read-failing", "warning", "Desk market reads are failing",
                                       f"The last read ended with '{health['last_error']}'. The desk retries every "
                                       "minute and still checks exits; an expired Scalable login needs a new login "
                                       "in Banks & brokers.", href, "Open the desk"))
        # Without an Alpaca key the stream never starts ("no_key"): that is the Alpaca connection's item.
        stream = get_setting_row(db, "desk_news_stream_json") or {}
        stream_at = _parse_dt(stream.get("news_stream_at")) if isinstance(stream, dict) else None
        if (isinstance(stream, dict) and stream.get("news_stream") not in (None, "connected", "no_key")
                and stream_at is not None and now - stream_at > timedelta(minutes=15)):
            items.append(AttentionItem("desk-news-stream", "warning", "Live news stream is down",
                                       f"Alpaca's news stream has been '{stream['news_stream']}' since "
                                       f"{stream_at.astimezone(ZoneInfo('Europe/Berlin')):%H:%M} Berlin. It reconnects "
                                       "on its own; check the Alpaca key if this stays.", href, "Open the desk"))
        local = now.astimezone(ZoneInfo("Europe/Berlin"))
        if local.weekday() < 5 and 8 <= local.hour < 22:
            cutoff = now - timedelta(minutes=10)
            # As the desk's quote_lost rule: counted from today's window start, so a position held
            # overnight is not "without a quote" before the issuers' first morning quotes.
            window_start = datetime.combine(local.date(), DESK_WINDOW_START, tzinfo=local.tzinfo)
            us_open = _us_cash_session_open(now)
            # A US underlying has no quote outside NYSE hours (Alpaca's reference is the cash session), so a
            # position held overnight is not "without a quote" at 10:00 Berlin; it is checked once NYSE is open.
            stale = [p for p in db.query(DeskPosition).filter(DeskPosition.status == "open").all()
                     if (us_open or not str(p.underlying_isin or "").upper().startswith("US"))
                     and p.last_quote_at is not None and max(p.last_quote_at if p.last_quote_at.tzinfo
                                                            else p.last_quote_at.replace(tzinfo=UTC),
                                                            _quote_clock_floor(p, window_start, now)) < cutoff]
            if stale:
                items.append(AttentionItem("desk-quote-lost", "warning", "Open paper position without a fresh quote",
                                           f"{len(stale)} position(s) have had no quote for 10 minutes.", href,
                                           "Open the desk"))
        # By the trade's own date, not when it was logged: the first reconcile logs every past trade at once.
        week_ago = (now - timedelta(days=7)).date().isoformat()
        recent = sum(1 for (payload,) in db.query(DeskEvent.payload).filter(DeskEvent.kind == "external_trade")
                     if str(_payload(payload).get("date") or "") >= week_ago)
        if recent:
            items.append(AttentionItem("desk-external", "info", "Derivative trades made outside the desk",
                                       f"{recent} real trade(s) in the last 7 days were logged and are scored "
                                       "separately.", href, "Open the desk"))
        years = health.get("macro_years") if isinstance(health, dict) else None
        if isinstance(years, list) and now.month == 12 and (now.year + 1) not in years:
            items.append(AttentionItem("desk-macro-calendar", "warning", "Desk macro calendar is missing next year",
                                       f"Add {now.year + 1} FOMC, ECB, CPI and payrolls dates to "
                                       "MACRO_EVENTS_BY_YEAR in decision/desk/calendar.py.", href, "Open the desk"))
    except Exception:  # noqa: BLE001 - the list must render without this source
        logger.debug("control_center: desk items failed", exc_info=True)


def _quote_clock_floor(p: Any, window_start: datetime, now: datetime) -> datetime:
    """As the desk's ``quote_clock_floor``: a US position's clock starts at NYSE's open, not the 08:05 window."""
    if not str(p.underlying_isin or "").upper().startswith("US"):
        return window_start
    try:
        import pandas as pd

        from app.foundation.data_backbone.bar_guard import _calendar

        cal = _calendar("XNYS")
        day = pd.Timestamp(now.astimezone(UTC).date())
        if cal.is_session(day):
            return max(window_start, cal.session_open(day).to_pydatetime())
    except Exception:  # noqa: BLE001 - the list must render without this check
        logger.debug("control_center: NYSE open unavailable", exc_info=True)
    return window_start


def _us_cash_session_open(now: datetime) -> bool:
    """Is NYSE in its regular session at *now*? An unusable calendar counts as open (the item may then fire)."""
    try:
        import pandas as pd

        from app.foundation.data_backbone.bar_guard import _calendar

        return bool(_calendar("XNYS").is_open_on_minute(pd.Timestamp(now.astimezone(UTC).replace(second=0, microsecond=0)), ignore_breaks=True))
    except Exception:  # noqa: BLE001 - the list must render without this check
        logger.debug("control_center: NYSE calendar unavailable", exc_info=True)
        return True


def _derivative_items(db: Session, clock: date, items: list[AttentionItem]) -> None:
    """Warrants without terms, close to expiry or past it (ADR 0026)."""
    from app.foundation.derivatives import attention

    try:
        found = attention(db, today=clock)
    except Exception:  # noqa: BLE001 - the list must render without this source
        logger.debug("control_center: derivative items failed", exc_info=True)
        return
    for item in found:
        severity: Severity = "warning" if item["severity"] == "warning" else "info"
        items.append(AttentionItem(
            item["id"], severity, item["title"], item["detail"], "/portfolio/holdings", "Open holdings",
        ))


def _worker_items(db: Session, heartbeat: dict[str, Any] | None, now: datetime, items: list[AttentionItem]) -> None:
    if heartbeat is None:
        items.append(AttentionItem(
            "worker-unknown", "info", "Background worker hasn't reported yet",
            "Schedules and restart tracking appear once a worker with this version is running.",
            "/settings/status", "View status",
        ))
        return
    beat_at = _parse_dt(heartbeat.get("beat_at"))
    interval = int(heartbeat.get("interval_minutes", 5))
    if beat_at is None or now - beat_at > timedelta(minutes=3 * interval):
        items.append(AttentionItem(
            "worker-down", "error", "Background worker is not running",
            "Last heartbeat " + (beat_at.strftime("%Y-%m-%d %H:%M UTC") if beat_at else "unknown")
            + ". Scheduled jobs (prices, regime, Discover) are not running.",
            "/settings/status", "View status",
        ))
    pending = pending_restart_keys(db, heartbeat)
    if pending:
        labels = ", ".join(CATALOG[key].label for key in pending)
        items.append(AttentionItem(
            "restart-pending", "warning", "Waiting for a worker restart",
            f"Saved but not active yet: {labels}. Restart quantfolio-worker to apply.",
            "/settings/status", "View status",
        ))


# Optional market-data providers: the app runs on yfinance without them, so a
# problem here is information unless the key itself is refused.
_OPTIONAL_DATA_PROVIDERS = {
    "alphavantage", "finnhub", "eod", "twelvedata", "databento", "tiingo", "alpaca", "massive", "fred", "openbb",
}
# Providers whose connection probe changed (it used to ask every one for the
# XETRA ETF EUNL.DE). A stored result without a probe symbol is from the old
# probe and says nothing about the key.
_PROBE_CHANGED = {"alphavantage", "finnhub", "eod", "twelvedata", "databento", "tiingo"}
# Reason codes (see providers.base.PROBE_REASONS) that are not a broken connection.
_HARMLESS_REASONS = {"not_applicable", "rate_limited"}
# Legacy fallback, ONLY for stored results with no reason code from a service
# whose probe never changed.
_LEGACY_BENIGN_MARKERS = ("rate limit", "429", "us listings only", "skipping")
_LEGACY_AUTH_MARKERS = ("401", "403", "unauthor", "forbidden", "invalid api key")


def _failure_reason(service: str, result: dict[str, Any]) -> str:
    """The structured reason of a failed test, or ``legacy`` / a best guess for old results."""
    code = result.get("reason")
    if isinstance(code, str) and code:
        return code
    if service in _PROBE_CHANGED and not result.get("probe_symbol"):
        return "legacy"
    lowered = str(result.get("message") or "").lower()
    if any(marker in lowered for marker in _LEGACY_BENIGN_MARKERS):
        return "not_applicable"
    if any(marker in lowered for marker in _LEGACY_AUTH_MARKERS):
        return "auth"
    return "unknown"


def _failure_severity(service: str, reason: str) -> Severity:
    """Warning only for a refused key, or a real failure of a non-optional service."""
    if reason == "auth":
        return "warning"
    if reason in ("legacy", "no_data") or service in _OPTIONAL_DATA_PROVIDERS:
        return "info"
    return "warning"


def _loads_meta(raw: str | None) -> dict[str, Any]:
    try:
        value = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _connection_items(db: Session, now: datetime, items: list[AttentionItem]) -> None:
    tests = get_connection_tests(db)
    configured = {row.service for row in db.query(ApiKey.service).all()}
    flagged: set[str] = set()
    for service, result in tests.items():
        connection = CONNECTIONS.get(service)
        if connection is None or result.get("ok"):
            continue
        if connection.secret and connection.secret not in configured:
            continue  # tested, then the credential was removed
        reason = _failure_reason(service, result)
        if reason in _HARMLESS_REASONS:
            continue  # a throttle or a coverage gap, not a broken connection
        flagged.add(service)
        legacy = reason == "legacy"
        items.append(AttentionItem(
            f"connection-{service}", _failure_severity(service, reason),
            f"{connection.label}: not tested yet" if legacy else f"{connection.label}: last test failed",
            "The saved result is from an older test. Run the test again." if legacy
            else str(result.get("message") or "The connection test failed."),
            _page(connection.group, service), "Fix",
        ))
    cutoff = now - PROVIDER_HEALTH_MAX_AGE
    rows = (
        db.query(ProviderHealth)
        .filter(ProviderHealth.capability == "status", ProviderHealth.configured.is_(True),
                ProviderHealth.available.is_(False))
        .all()
    )
    for row in rows:
        updated = row.updated_at if row.updated_at is None or row.updated_at.tzinfo else row.updated_at.replace(tzinfo=UTC)
        connection = CONNECTIONS.get(row.provider)
        if connection is None or row.provider in flagged or updated is None or updated < cutoff:
            continue
        meta = _loads_meta(row.meta_json)
        stored = meta.get("reason")
        reason = stored if isinstance(stored, str) else _failure_reason(
            row.provider, {"message": row.message, "probe_symbol": "n/a"}
        )
        if reason in _HARMLESS_REASONS:
            continue
        items.append(AttentionItem(
            f"provider-{row.provider}", _failure_severity(row.provider, reason), f"{connection.label} is unavailable",
            row.message or "The nightly provider probe failed.",
            _page(connection.group, row.provider), "Fix",
        ))


def _job_items(db: Session, heartbeat: dict[str, Any] | None, items: list[AttentionItem]) -> None:
    if heartbeat is None:
        return
    registered = {job["id"] for job in heartbeat.get("jobs", [])}
    newest = (
        db.query(JobRun.job_name, func.max(JobRun.started_at).label("started_at"))
        .group_by(JobRun.job_name)
        .subquery()
    )
    rows = (
        db.query(JobRun.job_name)
        .join(newest, (JobRun.job_name == newest.c.job_name) & (JobRun.started_at == newest.c.started_at))
        .filter(JobRun.status.in_(("error", "commit_failed")))
        .all()
    )
    failed = sorted(row.job_name for row in rows if row.job_name in registered)
    if failed:
        items.append(AttentionItem(
            "jobs-failed", "warning",
            f"{len(failed)} scheduled job{'s' if len(failed) > 1 else ''} failed on the last run",
            ", ".join(failed), "/settings/status#jobs", "View jobs",
        ))
    # A job that finished only part of its work (status "degraded") twice in a row: one bad night is noise.
    degraded = []
    for name in sorted(registered):
        last_two = [r.status for r in db.query(JobRun.status).filter(JobRun.job_name == name, JobRun.status != "running")
                    .order_by(JobRun.started_at.desc()).limit(2).all()]
        if len(last_two) == 2 and all(status == "degraded" for status in last_two):
            degraded.append(name)
    if degraded:
        items.append(AttentionItem(
            "jobs-degraded", "warning",
            f"{len(degraded)} scheduled job{'s' if len(degraded) > 1 else ''} only partly finished twice in a row",
            ", ".join(degraded), "/settings/status#jobs", "View jobs",
        ))


def _extract_items(clock: date, items: list[AttentionItem]) -> None:
    try:
        from app.foundation.data_engineering.extract_freshness import research_extract_freshness

        extracts = research_extract_freshness(today=clock)
    except Exception:
        logger.warning("Research extract freshness unavailable", exc_info=True)
        return
    stale = [e for e in extracts if e.get("stale")]
    # An extract with a live fallback (IBES: Yahoo's consensus) leaves nothing empty, so it is information,
    # not a warning (a warning goes to Telegram every morning).
    covered = [e for e in stale if e.get("key") in _EXTRACTS_WITH_FALLBACK]
    missing = [e for e in stale if e.get("key") not in _EXTRACTS_WITH_FALLBACK]
    if missing:
        names = ", ".join(str(e.get("label")) for e in missing)
        items.append(AttentionItem(
            "extracts-stale", "warning",
            f"{len(missing)} research extract{'s are' if len(missing) > 1 else ' is'} out of date",
            f"{names}. The Discover signals built on them stay empty until refreshed.",
            "/settings/status#extracts", "How to refresh",
        ))
    if covered:
        names = ", ".join(str(e.get("label")) for e in covered)
        items.append(AttentionItem(
            "extracts-stale-fallback", "info",
            f"{names} is out of date",
            "Discover uses the live Yahoo consensus instead. A refresh from WRDS adds the earnings-surprise figure.",
            "/settings/status#extracts", "How to refresh",
        ))


#: Stale extracts whose Discover signal has a live source in the meantime.
_EXTRACTS_WITH_FALLBACK = frozenset({"ibes_estimates"})


def _dkb_items(db: Session, now: datetime, items: list[AttentionItem]) -> None:
    if db.query(ApiKey.id).filter(ApiKey.service == "dkb").first() is None:
        items.append(AttentionItem(
            "dkb-missing", "info", "Bank not connected",
            "Connect DKB to sync your accounts and depot (read-only).",
            _page("banking", "dkb"), "Connect",
        ))
        return
    last = db.query(DkbSyncLog).order_by(DkbSyncLog.created_at.desc()).first()
    if last is None:
        return
    created = last.created_at if last.created_at.tzinfo else last.created_at.replace(tzinfo=UTC)
    if last.state in ("failed", "error"):
        items.append(AttentionItem(
            "dkb-failed", "warning", "Last DKB sync failed", last.message[:300],
            _page("banking"), "Open bank",
        ))
    elif now - created > timedelta(days=DKB_SYNC_STALE_DAYS):
        items.append(AttentionItem(
            "dkb-stale", "info", f"No DKB sync for {(now - created).days} days",
            "Holdings and cash are only as current as the last sync.",
            "/portfolio/accounts", "Sync now",
        ))


def _scalable_items(db: Session, settings: dict[str, Any], items: list[AttentionItem]) -> None:
    """Login expired, trade guard missing, stale sync, holdings waiting for review."""
    if not settings.get("scalable_enabled"):
        return
    from app.foundation.models.entities import BrokerSyncLog
    from app.foundation.broker_status import owner_user_id, status as scalable_status

    # One sc login per server, so one status: the owner's, or before the first
    # successful sync whoever tried last.
    user_id = owner_user_id(db) or (
        db.query(BrokerSyncLog.user_id)
        .filter(BrokerSyncLog.source == "scalable")
        .order_by(BrokerSyncLog.started_at.desc())
        .limit(1)
        .scalar()
    )
    state = scalable_status(db, user_id or "")
    if state["state"] == "login_required":
        items.append(AttentionItem(
            "scalable-login", "warning", "Scalable session expired",
            "Log in again on the server: sudo -u scalable-cli-user -H sc login --local-read-only",
            _page("banking", "scalable"), "How to log in",
        ))
    elif state["state"] == "guard_unattested":
        items.append(AttentionItem(
            "scalable-guard", "error", "Scalable trade guard missing",
            "Sync stopped: the CLI's trade controls don't refuse every order. "
            "Set [trade_controls] allowed_isins = [] in its config.toml.",
            _page("banking", "scalable"), "Fix",
        ))
    elif state["state"] == "not_installed":
        items.append(AttentionItem(
            "scalable-install", "info", "Scalable CLI not set up",
            "Sync is on, but the sc wrapper isn't installed or sudo isn't configured for it.",
            _page("banking", "scalable"), "Set up",
        ))
    elif state["state"] == "error":
        items.append(AttentionItem(
            "scalable-failed", "warning", "Last Scalable sync failed", str(state["message"])[:300],
            _page("banking", "scalable"), "Open",
        ))
    elif state["stale"]:
        items.append(AttentionItem(
            "scalable-stale", "info", "No Scalable sync for over 3 days",
            "Holdings and cash at Scalable are only as current as the last sync.",
            "/portfolio/accounts", "Sync now",
        ))
    if state["pending_reconciliation"]:
        n = state["pending_reconciliation"]
        items.append(AttentionItem(
            "scalable-review", "warning",
            f"{n} Scalable position{'s' if n > 1 else ''} match{'' if n > 1 else 'es'} a hand-entered holding",
            "They aren't counted until you choose: replace the manual row, or keep both.",
            "/portfolio/accounts#scalable-review", "Review",
        ))


def _trading212_items(db: Session, settings: dict[str, Any], items: list[AttentionItem]) -> None:
    """Key missing, refused or short of a permission; failed or stale sync; pies gone for a week."""
    if not settings.get("trading212_enabled"):
        return
    from app.foundation.models.entities import BrokerSyncLog
    from app.foundation.trading212_status import owner_user_id, status as t212_status

    # One saved key per installation, so one status: the owner's, or before
    # the first successful sync whoever tried last.
    user_id = owner_user_id(db) or (
        db.query(BrokerSyncLog.user_id)
        .filter(BrokerSyncLog.source == "trading212")
        .order_by(BrokerSyncLog.started_at.desc())
        .limit(1)
        .scalar()
    )
    state = t212_status(db, user_id or "")
    link = _page("banking", "trading212")
    if state["state"] == "not_configured":
        items.append(AttentionItem(
            "trading212-key-missing", "info", "Trading 212 key not saved",
            "Sync is on, but no API key and secret are saved.", link, "Set up",
        ))
    elif state["state"] == "key_invalid":
        items.append(AttentionItem(
            "trading212-key", "warning", "Trading 212 refused the API key",
            "The key was revoked, expired or mistyped: create a new one (Orders off) and save it.", link, "Fix",
        ))
    elif state["state"] == "key_scope":
        items.append(AttentionItem(
            "trading212-scope", "warning", "Trading 212 key lacks a permission",
            str(state["message"])[:300], link, "Fix",
        ))
    elif state["state"] == "error":
        items.append(AttentionItem(
            "trading212-failed", "warning", "Last Trading 212 sync failed", str(state["message"])[:300],
            link, "Open",
        ))
    elif state["stale"]:
        items.append(AttentionItem(
            "trading212-stale", "info", "Trading 212 not synced for two intervals",
            "Positions and cash at Trading 212 are only as current as the last sync.",
            "/portfolio/accounts", "Sync now",
        ))
    if state["pending_reconciliation"]:
        n = state["pending_reconciliation"]
        items.append(AttentionItem(
            "trading212-review", "warning",
            f"{n} Trading 212 position{'s' if n > 1 else ''} match{'' if n > 1 else 'es'} a hand-entered holding",
            "They aren't counted until you choose: replace the manual row, or keep both.",
            "/portfolio/accounts#trading212-review", "Review",
        ))
    if state["pies_stale"]:
        items.append(AttentionItem(
            "trading212-pies", "info", "Trading 212 pies unreadable for over a week",
            "The pie endpoints are deprecated upstream; the last read pies are shown. Positions are unaffected.",
            link, "Open",
        ))


def _setting_items(settings: dict[str, Any], clock: date, items: list[AttentionItem]) -> None:
    if settings.get("tax_nv_certificate"):
        valid_until = _parse_date(settings.get("tax_nv_valid_until"))
        if valid_until is None:
            items.append(AttentionItem(
                "nv-date-missing", "info", "NV certificate has no expiry date",
                "Add it so the cockpit can warn before it runs out.", _page("tax"), "Add date",
            ))
        elif valid_until < clock:
            items.append(AttentionItem(
                "nv-expired", "error", "NV certificate has expired",
                f"It ran out on {valid_until.isoformat()}; banks withhold tax again until you file a new one.",
                _page("tax"), "Update",
            ))
        elif (valid_until - clock).days <= NV_WARN_DAYS:
            items.append(AttentionItem(
                "nv-expiring", "warning", "NV certificate expires soon",
                f"Valid until {valid_until.isoformat()} ({(valid_until - clock).days} days).",
                _page("tax"), "Update",
            ))

    if not str(settings.get("sec_edgar_user_agent") or "").strip():
        items.append(AttentionItem(
            "sec-agent", "info", "SEC EDGAR contact missing",
            "sec.gov asks automated clients for a name and e-mail; the insider refresh sends a generic one.",
            _page("market_data", "sec_edgar"), "Add contact",
        ))

    basket = [s for s in str(settings.get("alphacrafter_index_basket") or "").split(",") if s.strip()]
    if 0 < len(basket) < ALPHACRAFTER_MIN_BASKET:
        items.append(AttentionItem(
            "alphacrafter-basket", "warning", "AlphaCrafter universe is ignored",
            f"It lists {len(basket)} tickers; under {ALPHACRAFTER_MIN_BASKET} the built-in 150-name "
            "universe is used instead. Clear it or add more names.",
            _page("research"), "Review",
        ))

    for key in ("isin_ticker_overrides", "etf_index_map"):
        if not isinstance(settings.get(key), dict):
            items.append(AttentionItem(
                f"json-{key}", "error", f"{CATALOG[key].label} is corrupted",
                "The stored value is not a JSON object, so it is ignored. Re-enter or clear it.",
                _page("market_data"), "Fix",
            ))


def _tax_table_items(clock: date, items: list[AttentionItem]) -> None:
    """January chore: the yearly tax tables must carry the current year (AGENTS.md, Tax cockpit)."""
    from app.foundation.tax_calc.jurisdictions.de.gain_harvest import (
        FAMILIENVERSICHERUNG_MONTHLY_LIMIT_BY_YEAR,
        GRUNDFREIBETRAG_BY_YEAR,
    )
    from app.foundation.tax_calc.jurisdictions.de.income_tax import TARIFF_BY_YEAR
    from app.foundation.tax_calc.jurisdictions.de.vorabpauschale import BASISZINS_BY_YEAR

    tables = {
        "Basiszins": BASISZINS_BY_YEAR,
        "Grundfreibetrag": GRUNDFREIBETRAG_BY_YEAR,
        "income-tax tariff": TARIFF_BY_YEAR,
        "Familienversicherung limit": FAMILIENVERSICHERUNG_MONTHLY_LIMIT_BY_YEAR,
    }
    missing = [name for name, table in tables.items() if clock.year not in table]
    if missing:
        items.append(AttentionItem(
            "tax-tables-year", "info", f"Tax tables lack {clock.year}",
            f"No {clock.year} value for: {', '.join(missing)}. The cockpit uses the latest known year and "
            "marks it as assumed. See docs/tax-tables-2027-prep.md for the January steps.",
            _page("tax"), "Open tax",
        ))


def _parse_date(value: Any) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _is_postgres(db: Session) -> bool:
    bind = db.get_bind()
    return bind is not None and bind.dialect.name == "postgresql"


def _backup_items(db: Session, now: datetime, items: list[AttentionItem]) -> None:
    """The nightly dump: missing, failed, or older than BACKUP_MAX_AGE."""
    try:
        with open(BACKUP_STATUS_FILE, encoding="utf-8") as handle:
            status = json.load(handle)
    except FileNotFoundError:
        # A dev or test database has no backup job; production must.
        if _is_postgres(db):
            items.append(AttentionItem(
                "backup-missing", "error", "No nightly database backup recorded",
                f"{BACKUP_STATUS_FILE} does not exist: the nightly backup has never run on this server. "
                "Run quantfolio-update (it installs the job), then check /var/log/quantfolio-backup.log.",
                "/settings/status", "View status",
            ))
        return
    except (OSError, ValueError) as exc:
        items.append(AttentionItem(
            "backup-unreadable", "warning", "Backup status unreadable", f"{BACKUP_STATUS_FILE}: {exc}",
            "/settings/status", "View status",
        ))
        return
    finished = _parse_dt(status.get("finished_at"))
    if status.get("status") != "ok":
        items.append(AttentionItem(
            "backup-failed", "error", "Last nightly backup failed",
            str(status.get("detail") or "See /var/log/quantfolio-backup.log on the app server."),
            "/settings/status", "View status",
        ))
    elif finished is None or now - finished > BACKUP_MAX_AGE:
        when = finished.strftime("%Y-%m-%d %H:%M UTC") if finished else "unknown"
        items.append(AttentionItem(
            "backup-stale", "error", "Database backup is out of date",
            f"The last good backup finished {when}. The nightly job has stopped running.",
            "/settings/status", "View status",
        ))


def _restore_test_items(now: datetime, items: list[AttentionItem]) -> None:
    """The monthly restore test: failed, or stopped running. Silent until it has run once."""
    try:
        with open(RESTORE_TEST_STATUS_FILE, encoding="utf-8") as handle:
            status = _payload(handle.read())
    except FileNotFoundError:
        return
    except OSError:
        status = {}
    finished = _parse_dt(status.get("finished_at"))
    if status.get("status") != "ok":
        items.append(AttentionItem(
            "restore-test-failed", "error", "Last restore test of the backup failed",
            str(status.get("detail") or "See /var/log/quantfolio-restore-test.log on the Proxmox host."),
            "/settings/status", "View status",
        ))
    elif finished is None or now - finished > RESTORE_TEST_MAX_AGE:
        when = finished.strftime("%Y-%m-%d") if finished else "an unknown day"
        items.append(AttentionItem(
            "restore-test-stale", "warning", "Backup restore test is overdue",
            f"The last one ran on {when}. It should run on the 1st of each month on the Proxmox host.",
            "/settings/status", "View status",
        ))


def _database_role_items(db: Session, items: list[AttentionItem]) -> None:
    """Postgres only: the app should not connect as a superuser, and PUBLIC should not create objects in ``public``.

    Both are CIS PostgreSQL benchmark items. A failed read says nothing, so it adds nothing.
    """
    if not _is_postgres(db):
        return
    try:
        is_super = bool(db.execute(text("SELECT rolsuper FROM pg_roles WHERE rolname = current_user")).scalar())
        public_create = bool(db.execute(text("SELECT has_schema_privilege('public', 'public', 'CREATE')")).scalar())
    except Exception:  # noqa: BLE001 - a role probe must never break the attention list
        db.rollback()
        return
    if is_super:
        items.append(AttentionItem(
            "db-superuser", "warning", "The app connects to the database as a superuser",
            "A bug or a leaked DATABASE_URL would then reach every database on the server. Use an owner role "
            "limited to this database (docs/runbooks/database-roles.md).",
            "/settings/status", "View status",
        ))
    if public_create:
        items.append(AttentionItem(
            "db-public-create", "warning", "Any database role can create tables in the public schema",
            "Run REVOKE CREATE ON SCHEMA public FROM PUBLIC (docs/runbooks/database-roles.md).",
            "/settings/status", "View status",
        ))


def _business_days_between(start: date, end: date) -> int:
    import numpy as np

    return int(np.busday_count(start, end)) if start < end else 0


def _price_items(db: Session, now: datetime, items: list[AttentionItem]) -> None:
    """Stale closes for the benchmark and every held instrument."""
    from app.foundation.live_positions import combined_positions, manual_holdings_filter
    from app.foundation.market import history
    from app.foundation.models.entities import Holding, User

    tickers = {PRICE_BENCHMARK}
    for (user_id,) in db.query(User.id).all():
        try:
            tickers.update(p.ticker for p in combined_positions(db, user_id, include_unreconciled=True) if p.ticker)
        except Exception:
            logger.warning("Holdings unavailable for the price check", exc_info=True)
    # Holdings entered by hand are not broker positions; their prices go stale the same way.
    tickers.update(t for (t,) in db.query(Holding.ticker).filter(manual_holdings_filter()).distinct() if t)
    production = _is_postgres(db)
    stale: list[str] = []
    for ticker in sorted(tickers):
        try:
            rows = history(db, ticker, days=30, allow_live=False)
        except Exception:
            rows = []
        last = max((row["date"] for row in rows if row.get("close") is not None and row.get("date")), default=None)
        if last is None:
            # A dev or test database simply has no prices; production must.
            if production:
                stale.append(f"{ticker} (none in 30 days)")
        elif _business_days_between(last, now.date()) > PRICE_STALE_BUSINESS_DAYS:
            stale.append(f"{ticker} (last {last.isoformat()})")
    if stale:
        benchmark_stale = any(s.startswith(PRICE_BENCHMARK + " ") for s in stale)
        items.append(AttentionItem(
            "prices-stale", "error" if benchmark_stale else "warning",
            f"{len(stale)} price series {'are' if len(stale) > 1 else 'is'} out of date",
            ", ".join(stale[:12]) + (" …" if len(stale) > 12 else "")
            + ". Values, the plan and the benchmark comparison use these closes.",
            "/settings/status#coverage", "View coverage",
        ))


def _cross_check_items(db: Session, now: datetime, items: list[AttentionItem]) -> None:
    """Stored series a second provider disagrees with (last 3 nights, newest verdict per symbol)."""
    from app.foundation.models.entities import PriceCrossCheck

    since = now.date() - timedelta(days=3)
    latest: dict[str, PriceCrossCheck] = {}
    for row in (
        db.query(PriceCrossCheck)
        .filter(PriceCrossCheck.checked_on >= since)
        .order_by(PriceCrossCheck.checked_on)
        .all()
    ):
        latest[row.symbol] = row
    errors = [r for r in latest.values() if r.verdict == "error" and r.action != "repulled"]
    warns = [r for r in latest.values() if r.verdict == "warn" and r.pattern != "spike"]
    if errors:
        items.append(AttentionItem(
            "prices-cross-check-error", "warning",
            f"{len(errors)} stored price series disagree with a second provider",
            ", ".join(f"{r.symbol} ({r.pattern}, {r.action})" for r in errors[:10])
            + ". A split or ×100 break no second check confirmed; returns computed from these series are suspect.",
            "/settings/status#coverage", "View coverage",
        ))
    if len(warns) >= 5:
        items.append(AttentionItem(
            "prices-cross-check-warn", "info",
            f"{len(warns)} stored price series drift from a second provider",
            ", ".join(f"{r.symbol} ({r.pattern})" for r in warns[:10])
            + ". Usually a dividend the next weekly re-pull restates, or bars that stopped updating.",
            "/settings/status#coverage", "View coverage",
        ))


def _sentiment_items(db: Session, now: datetime, items: list[AttentionItem]) -> None:
    """The worker scored recent news with the keyword fallback because FinBERT is not installed or failed to load."""
    from app.foundation.models.entities import NewsItem

    since = now - timedelta(days=3)
    rows = (
        db.query(NewsItem.sentiment_source, func.count())
        .filter(NewsItem.fetched_at >= since, NewsItem.sentiment_source.in_(("lexicon", "finbert")))
        .group_by(NewsItem.sentiment_source)
        .all()
    )
    counts = {source: n for source, n in rows}
    if counts.get("lexicon") and not counts.get("finbert"):
        items.append(AttentionItem(
            "news-sentiment-fallback", "warning",
            "News sentiment runs on a keyword list, not FinBERT",
            f"{counts['lexicon']} articles of the last 3 days were scored by the fallback; "
            "the stock pages, reports and Discover ignore those labels. Install the worker's "
            "bert extra (pip install -e \".[bert]\") and restart quantfolio-worker.",
            "/settings/status", "View status",
        ))


def _evidence_gate_items(db: Session, now: datetime, items: list[AttentionItem]) -> None:
    from app.foundation.factor_evidence import latest_evidence_gate

    gate = latest_evidence_gate(db)
    computed = _parse_dt(gate.get("computed_at")) if gate else None
    if gate is None or computed is None:
        return  # never run: the plan already says the satellite is locked
    if now - computed > EVIDENCE_GATE_MAX_AGE:
        items.append(AttentionItem(
            "evidence-gate-stale", "warning", "Evidence gate has not run this week",
            f"Last verdict {computed.strftime('%Y-%m-%d')}. It regrades every Sunday; check the evidence_gate job.",
            "/settings/status#jobs", "View jobs",
        ))


def _stuck_job_items(db: Session, heartbeat: dict[str, Any] | None, now: datetime, items: list[AttentionItem]) -> None:
    """Runs that never finished, and scheduled runs the scheduler missed."""
    cutoff = now - JOB_STUCK_AFTER
    stuck = sorted({
        name for (name, started) in db.query(JobRun.job_name, JobRun.started_at).filter(JobRun.status == "running").all()
        if started is not None and (started if started.tzinfo else started.replace(tzinfo=UTC)) < cutoff
    })
    if stuck:
        items.append(AttentionItem(
            "jobs-stuck", "warning", f"{len(stuck)} job{'s' if len(stuck) > 1 else ''} running for over 6 hours",
            ", ".join(stuck) + ". A worker restart marks them failed and frees the next run.",
            "/settings/status#jobs", "View jobs",
        ))
    if heartbeat is None:
        return
    beat_at = _parse_dt(heartbeat.get("beat_at"))
    if beat_at is None or now - beat_at > timedelta(minutes=3 * int(heartbeat.get("interval_minutes", 5))):
        return  # the worker-down item already covers it
    overdue = sorted(
        job["id"] for job in heartbeat.get("jobs", [])
        if (next_run := _parse_dt(job.get("next_run"))) is not None and beat_at - next_run > JOB_OVERDUE_AFTER
    )
    if overdue:
        items.append(AttentionItem(
            "jobs-overdue", "warning", f"{len(overdue)} scheduled job{'s' if len(overdue) > 1 else ''} overdue",
            ", ".join(overdue) + ". The scheduler is running but did not start them on time.",
            "/settings/status#jobs", "View jobs",
        ))


def _disk_items(items: list[AttentionItem]) -> None:
    try:
        usage = shutil.disk_usage("/")
    except OSError:
        return
    free = usage.free / usage.total if usage.total else 1.0
    if free < DISK_WARN_FREE:
        items.append(AttentionItem(
            "disk-low", "error" if free < DISK_ERROR_FREE else "warning", "App server disk almost full",
            f"{free:.0%} free ({usage.free / 1e9:.1f} GB). Backups and price data stop when it is full.",
            "/settings/status", "View status",
        ))


def _telegram_items(db: Session, items: list[AttentionItem]) -> None:
    """The self-check and the crash guard alert on Telegram; without a linked chat they reach only the bell."""
    if db.query(ApiKey.id).filter(ApiKey.service == "telegram").first() is None:
        items.append(AttentionItem(
            "telegram-missing", "warning", "Alerts have no Telegram bot",
            "The daily self-check and the crash guard send their alerts to Telegram. No bot token is saved, "
            "so they only reach the bell in this app.",
            _page("notes_alerts", "telegram"), "Set up",
        ))
        return
    linked = (
        db.query(TelegramAccount.id)
        .join(User, User.id == TelegramAccount.user_id)
        .filter(User.role == "admin")
        .first()
    )
    if linked is None:
        items.append(AttentionItem(
            "telegram-unlinked", "warning", "Telegram bot is not linked to you",
            "A bot token is saved, but no admin has linked a chat, so alerts only reach the bell. "
            "Generate a pairing code and send '/start CODE' to the bot.",
            _page("notes_alerts", "telegram"), "Link",
        ))


def _alert_budget_items(db: Session, now: datetime, items: list[AttentionItem]) -> None:
    from app.foundation import alert_budget

    week = alert_budget.weekly(db, now=now)
    if week["over_budget"]:
        top = ", ".join(f"{k} {v}" for k, v in list(week["by_source"].items())[:3])
        items.append(AttentionItem(
            "alerts-over-budget", "info", "Many Telegram alerts this week",
            f"{week['total']} sent since Monday against a budget of {week['budget']} ({top}). Frequent pushes make "
            "people trade more; trim the noisiest source or raise the budget on purpose.",
            _page("notes_alerts", "telegram"), "Open alert settings",
        ))


def _error_items(db: Session, now: datetime, items: list[AttentionItem]) -> None:
    from app.foundation.app_errors import recent_errors

    errors = recent_errors(db, since=timedelta(days=1), now=now)
    if not errors:
        return
    # A row's count is since it was first seen, not per day, so the title counts
    # the distinct errors seen today and the detail labels the totals as such.
    distinct = len(errors)
    top = "; ".join(f"{e['kind']} at {e['location']} ({e['count']}× in all)" for e in errors[:3])
    items.append(AttentionItem(
        "app-errors", "warning",
        f"{distinct} unexpected error{'s' if distinct > 1 else ''} seen in the last day",
        top + (" …" if distinct > 3 else ""),
        "/settings/status#errors", "View errors",
    ))
