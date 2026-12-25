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

from app.foundation.family import FAMILY_ROLE
from app.foundation.lang import day, num, tr, use_lang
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


def attention_items(db: Session, *, today: date | None = None, lang: str = "en") -> list[dict[str, Any]]:
    """The list, most severe first; *lang* ``de`` words it in German (Telegram keeps the English default)."""
    with use_lang(lang):
        return _attention_items(db, today=today)


def _attention_items(db: Session, *, today: date | None) -> list[dict[str, Any]]:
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
            items.append(AttentionItem("desk-halted", "warning", tr("Desk halted", "Desk angehalten"),
                                       tr(f"Reason: {halt.get('reason') or 'none given'}. Resume it on the Desk page.",
                                          f"Grund: {halt.get('reason') or 'keiner angegeben'}. Auf der Desk-Seite wieder starten."),
                                       href, tr("Open the desk", "Desk öffnen")))
        if db.query(DeskEvent.id).first() is not None:
            ok, bad = verify_chain_cached(db)
            if not ok:
                items.append(AttentionItem("desk-chain-broken", "error", tr("Desk ledger chain is broken", "Die Kette im Desk-Journal ist unterbrochen"),
                                           tr(f"The hash chain fails at event {bad}: a row was changed or removed.",
                                              f"Die Hash-Kette bricht bei Ereignis {bad}: Eine Zeile wurde geändert oder entfernt."),
                                           href, tr("Open the desk", "Desk öffnen")))
        if isinstance(health, dict) and health.get("wrapper_outdated"):
            items.append(AttentionItem("desk-wrapper", "warning", tr("Scalable wrapper lacks the desk reads", "Dem Scalable-Wrapper fehlen die Desk-Abfragen"),
                                       tr("Run infra/scalable/install.sh as root so the wrapper allows quote, derivatives search, chart and "
                                          "security-news.", "infra/scalable/install.sh als root ausführen, damit der Wrapper quote, "
                                          "derivatives search, chart und security-news erlaubt."), href, tr("Open the desk", "Desk öffnen")))
        if _wrapper_outdated(get_public_settings(db)) and not (isinstance(health, dict) and health.get("wrapper_outdated")):
            items.append(AttentionItem("desk-wrapper-file", "error", tr("sc wrapper out of date", "sc-Wrapper ist veraltet"),
                                       tr("Run infra/scalable/install.sh as root: the installed wrapper differs from the one in the repo and "
                                          "may lack the desk reads.", "infra/scalable/install.sh als root ausführen: Der installierte "
                                          "Wrapper weicht von dem im Repository ab und kann die Desk-Abfragen nicht enthalten."), href, tr("Open the desk", "Desk öffnen")))
        if isinstance(health, dict) and health.get("last_error") and not health.get("wrapper_outdated"):
            items.append(AttentionItem("desk-read-failing", "warning", tr("Desk market reads are failing", "Die Marktabfragen des Desks schlagen fehl"),
                                       tr(f"The last read ended with '{health['last_error']}'. The desk retries every minute and still checks "
                                          "exits; an expired Scalable login needs a new login in Banks & brokers.",
                                          f"Die letzte Abfrage endete mit '{health['last_error']}'. Der Desk versucht es jede Minute "
                                          "erneut und prüft weiter die Ausstiege; bei abgelaufener Scalable-Anmeldung bitte unter "
                                          "Banken & Broker neu anmelden."), href, tr("Open the desk", "Desk öffnen")))
        # Without an Alpaca key the stream never starts ("no_key"): that is the Alpaca connection's item.
        stream = get_setting_row(db, "desk_news_stream_json") or {}
        stream_at = _parse_dt(stream.get("news_stream_at")) if isinstance(stream, dict) else None
        if (isinstance(stream, dict) and stream.get("news_stream") not in (None, "connected", "no_key")
                and stream_at is not None and now - stream_at > timedelta(minutes=15)):
            items.append(AttentionItem("desk-news-stream", "warning", tr("Live news stream is down", "Der Live-Nachrichtenstrom ist ausgefallen"),
                                       tr(f"Alpaca's news stream has been '{stream['news_stream']}' since "
                                          f"{stream_at.astimezone(ZoneInfo('Europe/Berlin')):%H:%M} Berlin. It reconnects on its own; "
                                          "check the Alpaca key if this stays.",
                                          f"Alpacas Nachrichtenstrom ist seit {stream_at.astimezone(ZoneInfo('Europe/Berlin')):%H:%M} Uhr "
                                          f"(Berlin) '{stream['news_stream']}'. Er verbindet sich selbst neu; bleibt das so, den "
                                          "Alpaca-Schlüssel prüfen."), href, tr("Open the desk", "Desk öffnen")))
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
                items.append(AttentionItem("desk-quote-lost", "warning", tr("Open paper position without a fresh quote", "Offene Papierposition ohne aktuellen Kurs"),
                                           tr(f"{len(stale)} position(s) have had no quote for 10 minutes.",
                                              f"{len(stale)} Position(en) seit 10 Minuten ohne Kurs."), href,
                                           tr("Open the desk", "Desk öffnen")))
        # By the trade's own date, not when it was logged: the first reconcile logs every past trade at once.
        week_ago = (now - timedelta(days=7)).date().isoformat()
        recent = sum(1 for (payload,) in db.query(DeskEvent.payload).filter(DeskEvent.kind == "external_trade")
                     if str(_payload(payload).get("date") or "") >= week_ago)
        if recent:
            items.append(AttentionItem("desk-external", "info", tr("Derivative trades made outside the desk", "Derivate-Geschäfte außerhalb des Desks"),
                                       tr(f"{recent} real trade(s) in the last 7 days were logged and are scored separately.",
                                          f"{recent} echte Geschäft(e) der letzten 7 Tage wurden erfasst und getrennt bewertet."), href, tr("Open the desk", "Desk öffnen")))
        years = health.get("macro_years") if isinstance(health, dict) else None
        if isinstance(years, list) and now.month == 12 and (now.year + 1) not in years:
            items.append(AttentionItem("desk-macro-calendar", "warning", tr("Desk macro calendar is missing next year", "Dem Makro-Kalender des Desks fehlt das nächste Jahr"),
                                       tr(f"Add {now.year + 1} FOMC, ECB, CPI and payrolls dates to MACRO_EVENTS_BY_YEAR in "
                                          "decision/desk/calendar.py.", f"Die Termine {now.year + 1} für FOMC, EZB, Inflation und "
                                          "Arbeitsmarkt in MACRO_EVENTS_BY_YEAR (decision/desk/calendar.py) eintragen."), href, tr("Open the desk", "Desk öffnen")))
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
            item["id"], severity, item["title"], item["detail"], "/portfolio/holdings", tr("Open holdings", "Positionen öffnen"),
        ))


def _worker_items(db: Session, heartbeat: dict[str, Any] | None, now: datetime, items: list[AttentionItem]) -> None:
    if heartbeat is None:
        items.append(AttentionItem(
            "worker-unknown", "info", tr("Background worker hasn't reported yet", "Der Hintergrunddienst hat sich noch nicht gemeldet"),
            tr("Schedules and restart tracking appear once a worker with this version is running.",
               "Zeitpläne und Neustarts erscheinen, sobald ein Hintergrunddienst dieser Version läuft."),
            "/settings/status", tr("View status", "Status ansehen"),
        ))
        return
    beat_at = _parse_dt(heartbeat.get("beat_at"))
    interval = int(heartbeat.get("interval_minutes", 5))
    if beat_at is None or now - beat_at > timedelta(minutes=3 * interval):
        items.append(AttentionItem(
            "worker-down", "error", tr("Background worker is not running", "Der Hintergrunddienst läuft nicht"),
            tr("Last heartbeat ", "Letztes Lebenszeichen ")
            + (day(beat_at.strftime("%Y-%m-%d %H:%M UTC")) if beat_at else tr("unknown", "unbekannt"))
            + tr(". Scheduled jobs (prices, regime, Discover) are not running.",
                 ". Geplante Aufgaben (Kurse, Marktphase, Discover) laufen nicht."),
            "/settings/status", tr("View status", "Status ansehen"),
        ))
    pending = pending_restart_keys(db, heartbeat)
    if pending:
        labels = ", ".join(CATALOG[key].label for key in pending)
        items.append(AttentionItem(
            "restart-pending", "warning", tr("Waiting for a worker restart", "Neustart des Hintergrunddienstes nötig"),
            tr(f"Saved but not active yet: {labels}. Restart quantfolio-worker to apply.",
               f"Gespeichert, aber noch nicht aktiv: {labels}. quantfolio-worker neu starten."),
            "/settings/status", tr("View status", "Status ansehen"),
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
            tr(f"{connection.label}: not tested yet", f"{connection.label}: noch nicht getestet") if legacy
            else tr(f"{connection.label}: last test failed", f"{connection.label}: letzter Test fehlgeschlagen"),
            tr("The saved result is from an older test. Run the test again.",
               "Das gespeicherte Ergebnis stammt von einem älteren Test. Bitte erneut testen.") if legacy
            else str(result.get("message") or tr("The connection test failed.", "Der Verbindungstest ist fehlgeschlagen.")),
            _page(connection.group, service), tr("Fix", "Beheben"),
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
            f"provider-{row.provider}", _failure_severity(row.provider, reason), tr(f"{connection.label} is unavailable", f"{connection.label} ist nicht erreichbar"),
            row.message or tr("The nightly provider probe failed.", "Die nächtliche Prüfung des Anbieters ist fehlgeschlagen."),
            _page(connection.group, row.provider), tr("Fix", "Beheben"),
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
            tr(f"{len(failed)} scheduled job{'s' if len(failed) > 1 else ''} failed on the last run",
               f"{len(failed)} geplante Aufgabe{'n' if len(failed) > 1 else ''} beim letzten Lauf fehlgeschlagen"),
            ", ".join(failed), "/settings/status#jobs", tr("View jobs", "Aufgaben ansehen"),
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
            tr(f"{len(degraded)} scheduled job{'s' if len(degraded) > 1 else ''} only partly finished twice in a row",
               f"{len(degraded)} geplante Aufgabe{'n' if len(degraded) > 1 else ''} zweimal nacheinander nur teilweise fertig"),
            ", ".join(degraded), "/settings/status#jobs", tr("View jobs", "Aufgaben ansehen"),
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
            tr(f"{len(missing)} research extract{'s are' if len(missing) > 1 else ' is'} out of date",
               f"{len(missing)} Forschungsdatensatz/-sätze veraltet"),
            tr(f"{names}. The Discover signals built on them stay empty until refreshed.",
               f"{names}. Die darauf beruhenden Discover-Signale bleiben leer, bis sie aktualisiert sind."),
            "/settings/status#extracts", tr("How to refresh", "So aktualisieren"),
        ))
    if covered:
        names = ", ".join(str(e.get("label")) for e in covered)
        items.append(AttentionItem(
            "extracts-stale-fallback", "info",
            tr(f"{names} is out of date", f"{names} ist veraltet"),
            tr("Discover uses the live Yahoo consensus instead. A refresh from WRDS adds the earnings-surprise figure.",
               "Discover nutzt solange den aktuellen Yahoo-Konsens. Eine Aktualisierung aus WRDS ergänzt die Gewinnüberraschung."),
            "/settings/status#extracts", tr("How to refresh", "So aktualisieren"),
        ))


#: Stale extracts whose Discover signal has a live source in the meantime.
_EXTRACTS_WITH_FALLBACK = frozenset({"ibes_estimates"})


def _dkb_items(db: Session, now: datetime, items: list[AttentionItem]) -> None:
    if db.query(ApiKey.id).filter(ApiKey.service == "dkb").first() is None:
        items.append(AttentionItem(
            "dkb-missing", "info", tr("Bank not connected", "Bank nicht verbunden"),
            tr("Connect DKB to sync your accounts and depot (read-only).",
               "DKB verbinden, um Konten und Depot abzugleichen (nur lesend)."),
            _page("banking", "dkb"), tr("Connect", "Verbinden"),
        ))
        return
    # The owner's own updates only: a family member's failed update is theirs, and their
    # successful one must not hide that the owner's bank has not synced.
    last = (
        db.query(DkbSyncLog)
        .join(User, DkbSyncLog.user_id == User.id)
        .filter(User.role != FAMILY_ROLE)
        .order_by(DkbSyncLog.created_at.desc())
        .first()
    )
    if last is None:
        return
    created = last.created_at if last.created_at.tzinfo else last.created_at.replace(tzinfo=UTC)
    if last.state in ("failed", "error"):
        items.append(AttentionItem(
            "dkb-failed", "warning", tr("Last DKB sync failed", "Letzter DKB-Abgleich fehlgeschlagen"), last.message[:300],
            _page("banking"), tr("Open bank", "Bank öffnen"),
        ))
    elif now - created > timedelta(days=DKB_SYNC_STALE_DAYS):
        items.append(AttentionItem(
            "dkb-stale", "info", tr(f"No DKB sync for {(now - created).days} days", f"Seit {(now - created).days} Tagen kein DKB-Abgleich"),
            tr("Holdings and cash are only as current as the last sync.",
               "Positionen und Guthaben sind nur so aktuell wie der letzte Abgleich."),
            "/portfolio/accounts", tr("Sync now", "Jetzt abgleichen"),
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
            "scalable-login", "warning", tr("Scalable session expired", "Scalable-Sitzung abgelaufen"),
            tr("Log in again on the server: sudo -u scalable-cli-user -H sc login --local-read-only",
               "Auf dem Server neu anmelden: sudo -u scalable-cli-user -H sc login --local-read-only"),
            _page("banking", "scalable"), tr("How to log in", "So anmelden"),
        ))
    elif state["state"] == "guard_unattested":
        items.append(AttentionItem(
            "scalable-guard", "error", tr("Scalable trade guard missing", "Scalable-Handelssperre fehlt"),
            tr("Sync stopped: the CLI's trade controls don't refuse every order. Set [trade_controls] allowed_isins = [] "
               "in its config.toml.", "Abgleich gestoppt: Die Handelssperre der CLI lehnt nicht jede Order ab. "
               "In der config.toml [trade_controls] allowed_isins = [] setzen."),
            _page("banking", "scalable"), tr("Fix", "Beheben"),
        ))
    elif state["state"] == "not_installed":
        items.append(AttentionItem(
            "scalable-install", "info", tr("Scalable CLI not set up", "Scalable-CLI nicht eingerichtet"),
            tr("Sync is on, but the sc wrapper isn't installed or sudo isn't configured for it.",
               "Der Abgleich ist eingeschaltet, aber der sc-Wrapper ist nicht installiert oder sudo nicht dafür eingerichtet."),
            _page("banking", "scalable"), tr("Set up", "Einrichten"),
        ))
    elif state["state"] == "error":
        items.append(AttentionItem(
            "scalable-failed", "warning", tr("Last Scalable sync failed", "Letzter Scalable-Abgleich fehlgeschlagen"), str(state["message"])[:300],
            _page("banking", "scalable"), tr("Open", "Öffnen"),
        ))
    elif state["stale"]:
        items.append(AttentionItem(
            "scalable-stale", "info", tr("No Scalable sync for over 3 days", "Seit über 3 Tagen kein Scalable-Abgleich"),
            tr("Holdings and cash at Scalable are only as current as the last sync.",
               "Positionen und Guthaben bei Scalable sind nur so aktuell wie der letzte Abgleich."),
            "/portfolio/accounts", tr("Sync now", "Jetzt abgleichen"),
        ))
    if state["pending_reconciliation"]:
        n = state["pending_reconciliation"]
        items.append(AttentionItem(
            "scalable-review", "warning",
            tr(f"{n} Scalable position{'s' if n > 1 else ''} match{'' if n > 1 else 'es'} a hand-entered holding",
               f"{n} Scalable-Position{'en entsprechen' if n > 1 else ' entspricht'} einem von Hand erfassten Eintrag"),
            tr("They aren't counted until you choose: replace the manual row, or keep both.",
               "Sie zählen erst, wenn Sie wählen: den Handeintrag ersetzen oder beide behalten."),
            "/portfolio/accounts#scalable-review", tr("Review", "Prüfen"),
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
            "trading212-key-missing", "info", tr("Trading 212 key not saved", "Trading-212-Schlüssel nicht gespeichert"),
            tr("Sync is on, but no API key and secret are saved.",
                                  "Der Abgleich ist eingeschaltet, aber API-Schlüssel und Secret fehlen."), link, tr("Set up", "Einrichten"),
        ))
    elif state["state"] == "key_invalid":
        items.append(AttentionItem(
            "trading212-key", "warning", tr("Trading 212 refused the API key", "Trading 212 lehnt den API-Schlüssel ab"),
            tr("The key was revoked, expired or mistyped: create a new one (Orders off) and save it.",
               "Der Schlüssel wurde widerrufen, ist abgelaufen oder falsch: neu anlegen (ohne Orders-Recht) und speichern."), link, tr("Fix", "Beheben"),
        ))
    elif state["state"] == "key_scope":
        items.append(AttentionItem(
            "trading212-scope", "warning", tr("Trading 212 key lacks a permission", "Dem Trading-212-Schlüssel fehlt eine Berechtigung"),
            str(state["message"])[:300], link, tr("Fix", "Beheben"),
        ))
    elif state["state"] == "error":
        items.append(AttentionItem(
            "trading212-failed", "warning", tr("Last Trading 212 sync failed", "Letzter Trading-212-Abgleich fehlgeschlagen"), str(state["message"])[:300],
            link, tr("Open", "Öffnen"),
        ))
    elif state["stale"]:
        items.append(AttentionItem(
            "trading212-stale", "info", tr("Trading 212 not synced for two intervals", "Trading 212 seit zwei Intervallen nicht abgeglichen"),
            tr("Positions and cash at Trading 212 are only as current as the last sync.",
               "Positionen und Guthaben bei Trading 212 sind nur so aktuell wie der letzte Abgleich."),
            "/portfolio/accounts", tr("Sync now", "Jetzt abgleichen"),
        ))
    if state["pending_reconciliation"]:
        n = state["pending_reconciliation"]
        items.append(AttentionItem(
            "trading212-review", "warning",
            tr(f"{n} Trading 212 position{'s' if n > 1 else ''} match{'' if n > 1 else 'es'} a hand-entered holding",
               f"{n} Trading 212-Position{'en entsprechen' if n > 1 else ' entspricht'} einem von Hand erfassten Eintrag"),
            tr("They aren't counted until you choose: replace the manual row, or keep both.",
               "Sie zählen erst, wenn Sie wählen: den Handeintrag ersetzen oder beide behalten."),
            "/portfolio/accounts#trading212-review", tr("Review", "Prüfen"),
        ))
    if state["pies_stale"]:
        items.append(AttentionItem(
            "trading212-pies", "info", tr("Trading 212 pies unreadable for over a week", "Trading-212-Pies seit über einer Woche nicht lesbar"),
            tr("The pie endpoints are deprecated upstream; the last read pies are shown. Positions are unaffected.",
               "Die Pie-Schnittstelle ist bei Trading 212 abgekündigt; die zuletzt gelesenen Pies werden gezeigt. "
               "Positionen sind nicht betroffen."),
            link, tr("Open", "Öffnen"),
        ))


def _setting_items(settings: dict[str, Any], clock: date, items: list[AttentionItem]) -> None:
    if settings.get("tax_nv_certificate"):
        valid_until = _parse_date(settings.get("tax_nv_valid_until"))
        if valid_until is None:
            items.append(AttentionItem(
                "nv-date-missing", "info", tr("NV certificate has no expiry date", "NV-Bescheinigung ohne Ablaufdatum"),
                tr("Add it so the cockpit can warn before it runs out.",
                                                "Bitte eintragen, damit rechtzeitig gewarnt wird."), _page("tax"), tr("Add date", "Datum eintragen"),
            ))
        elif valid_until < clock:
            items.append(AttentionItem(
                "nv-expired", "error", tr("NV certificate has expired", "NV-Bescheinigung abgelaufen"),
                tr(f"It ran out on {valid_until.isoformat()}; banks withhold tax again until you file a new one.",
                   f"Sie ist am {day(valid_until)} abgelaufen; die Banken behalten wieder Steuer ein, bis eine neue vorliegt."),
                _page("tax"), tr("Update", "Aktualisieren"),
            ))
        elif (valid_until - clock).days <= NV_WARN_DAYS:
            items.append(AttentionItem(
                "nv-expiring", "warning", tr("NV certificate expires soon", "NV-Bescheinigung läuft bald ab"),
                tr(f"Valid until {valid_until.isoformat()} ({(valid_until - clock).days} days).",
                   f"Gültig bis {day(valid_until)} ({(valid_until - clock).days} Tage)."),
                _page("tax"), tr("Update", "Aktualisieren"),
            ))

    if not str(settings.get("sec_edgar_user_agent") or "").strip():
        items.append(AttentionItem(
            "sec-agent", "info", tr("SEC EDGAR contact missing", "Kontakt für SEC EDGAR fehlt"),
            tr("sec.gov asks automated clients for a name and e-mail; the insider refresh sends a generic one.",
               "sec.gov verlangt von Programmen Namen und E-Mail; der Insider-Abruf sendet eine allgemeine Angabe."),
            _page("market_data", "sec_edgar"), tr("Add contact", "Kontakt eintragen"),
        ))

    basket = [s for s in str(settings.get("alphacrafter_index_basket") or "").split(",") if s.strip()]
    if 0 < len(basket) < ALPHACRAFTER_MIN_BASKET:
        items.append(AttentionItem(
            "alphacrafter-basket", "warning", tr("AlphaCrafter universe is ignored", "Das AlphaCrafter-Universum wird ignoriert"),
            tr(f"It lists {len(basket)} tickers; under {ALPHACRAFTER_MIN_BASKET} the built-in 150-name universe is used "
               "instead. Clear it or add more names.", f"Es enthält {len(basket)} Ticker; unter {ALPHACRAFTER_MIN_BASKET} "
               "wird stattdessen das eingebaute Universum mit 150 Werten benutzt. Leeren oder ergänzen."),
            _page("research"), tr("Review", "Prüfen"),
        ))

    for key in ("isin_ticker_overrides", "etf_index_map"):
        if not isinstance(settings.get(key), dict):
            items.append(AttentionItem(
                f"json-{key}", "error", tr(f"{CATALOG[key].label} is corrupted", f"{CATALOG[key].label} ist beschädigt"),
                tr("The stored value is not a JSON object, so it is ignored. Re-enter or clear it.",
                   "Der gespeicherte Wert ist kein JSON-Objekt und wird ignoriert. Neu eintragen oder leeren."),
                _page("market_data"), tr("Fix", "Beheben"),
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
        tr("income-tax tariff", "Einkommensteuertarif"): TARIFF_BY_YEAR,
        tr("Familienversicherung limit", "Grenze der Familienversicherung"): FAMILIENVERSICHERUNG_MONTHLY_LIMIT_BY_YEAR,
    }
    missing = [name for name, table in tables.items() if clock.year not in table]
    if missing:
        items.append(AttentionItem(
            "tax-tables-year", "info", tr(f"Tax tables lack {clock.year}", f"Den Steuertabellen fehlt {clock.year}"),
            tr(f"No {clock.year} value for: {', '.join(missing)}. The cockpit uses the latest known year and marks it "
               "as assumed. See docs/tax-tables-2027-prep.md for the January steps.",
               f"Kein Wert für {clock.year}: {', '.join(missing)}. Die Steuerübersicht nutzt das letzte bekannte Jahr und "
               "kennzeichnet es als angenommen. Schritte für Januar: docs/tax-tables-2027-prep.md."),
            _page("tax"), tr("Open tax", "Steuern öffnen"),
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
                "backup-missing", "error", tr("No nightly database backup recorded", "Keine nächtliche Datenbanksicherung vorhanden"),
                tr(f"{BACKUP_STATUS_FILE} does not exist: the nightly backup has never run on this server. Run quantfolio-update "
                   "(it installs the job), then check /var/log/quantfolio-backup.log.",
                   f"{BACKUP_STATUS_FILE} fehlt: Die nächtliche Sicherung ist auf diesem Server nie gelaufen. "
                   "quantfolio-update ausführen (richtet sie ein), dann /var/log/quantfolio-backup.log prüfen."),
                "/settings/status", tr("View status", "Status ansehen"),
            ))
        return
    except (OSError, ValueError) as exc:
        items.append(AttentionItem(
            "backup-unreadable", "warning", tr("Backup status unreadable", "Sicherungsstatus nicht lesbar"), f"{BACKUP_STATUS_FILE}: {exc}",
            "/settings/status", tr("View status", "Status ansehen"),
        ))
        return
    finished = _parse_dt(status.get("finished_at"))
    if status.get("status") != "ok":
        items.append(AttentionItem(
            "backup-failed", "error", tr("Last nightly backup failed", "Die letzte nächtliche Sicherung ist fehlgeschlagen"),
            str(status.get("detail") or tr("See /var/log/quantfolio-backup.log on the app server.",
                                          "Siehe /var/log/quantfolio-backup.log auf dem App-Server.")),
            "/settings/status", tr("View status", "Status ansehen"),
        ))
    elif finished is None or now - finished > BACKUP_MAX_AGE:
        when = day(finished.strftime("%Y-%m-%d %H:%M UTC")) if finished else tr("unknown", "unbekannt")
        items.append(AttentionItem(
            "backup-stale", "error", tr("Database backup is out of date", "Die Datenbanksicherung ist veraltet"),
            tr(f"The last good backup finished {when}. The nightly job has stopped running.",
               f"Die letzte gute Sicherung: {when}. Die nächtliche Aufgabe läuft nicht mehr."),
            "/settings/status", tr("View status", "Status ansehen"),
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
            "restore-test-failed", "error",
            tr("Last restore test of the backup failed", "Der letzte Wiederherstellungstest der Sicherung ist fehlgeschlagen"),
            str(status.get("detail") or tr("See /var/log/quantfolio-restore-test.log on the Proxmox host.",
                                           "Siehe /var/log/quantfolio-restore-test.log auf dem Proxmox-Host.")),
            "/settings/status", tr("View status", "Status ansehen"),
        ))
    elif finished is None or now - finished > RESTORE_TEST_MAX_AGE:
        when = day(finished.date()) if finished else tr("an unknown day", "einem unbekannten Tag")
        items.append(AttentionItem(
            "restore-test-stale", "warning",
            tr("Backup restore test is overdue", "Der Wiederherstellungstest der Sicherung ist überfällig"),
            tr(f"The last one ran on {when}. It should run on the 1st of each month on the Proxmox host.",
               f"Der letzte lief am {when}. Er sollte am 1. jedes Monats auf dem Proxmox-Host laufen."),
            "/settings/status", tr("View status", "Status ansehen"),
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
            "db-superuser", "warning", tr("The app connects to the database as a superuser", "Die App verbindet sich als Superuser mit der Datenbank"),
            tr("A bug or a leaked DATABASE_URL would then reach every database on the server. Use an owner role limited to "
               "this database (docs/runbooks/database-roles.md).", "Ein Fehler oder eine bekannt gewordene DATABASE_URL "
               "käme dann an jede Datenbank des Servers. Eine auf diese Datenbank beschränkte Rolle verwenden "
               "(docs/runbooks/database-roles.md)."),
            "/settings/status", tr("View status", "Status ansehen"),
        ))
    if public_create:
        items.append(AttentionItem(
            "db-public-create", "warning", tr("Any database role can create tables in the public schema", "Jede Datenbankrolle kann Tabellen im public-Schema anlegen"),
            tr("Run REVOKE CREATE ON SCHEMA public FROM PUBLIC (docs/runbooks/database-roles.md).",
               "REVOKE CREATE ON SCHEMA public FROM PUBLIC ausführen (docs/runbooks/database-roles.md)."),
            "/settings/status", tr("View status", "Status ansehen"),
        ))


def _business_days_between(start: date, end: date) -> int:
    import numpy as np

    return int(np.busday_count(start, end)) if start < end else 0


def _price_items(db: Session, now: datetime, items: list[AttentionItem]) -> None:
    """Stale closes for the benchmark and every held instrument."""
    from app.foundation.live_positions import combined_positions, manual_holdings_filter
    from app.foundation.market import history
    from app.foundation.models.entities import Holding, Portfolio

    def held(member: bool) -> set[str]:
        role = User.role == FAMILY_ROLE if member else User.role != FAMILY_ROLE
        found: set[str] = set()
        for (user_id,) in db.query(User.id).filter(role).all():
            try:
                found.update(p.ticker for p in combined_positions(db, user_id, include_unreconciled=True) if p.ticker)
            except Exception:
                logger.warning("Holdings unavailable for the price check", exc_info=True)
        # Holdings entered by hand are not broker positions; their prices go stale the same way.
        typed = db.query(Holding.ticker).join(Portfolio).join(User, Portfolio.user_id == User.id)
        found.update(t for (t,) in typed.filter(role, manual_holdings_filter()).distinct() if t)
        return found

    own = held(member=False) | {PRICE_BENCHMARK}
    # Family members' series are watched too, but what they hold is not the owner's to read: counted, never named.
    tickers = own | held(member=True)
    production = _is_postgres(db)
    stale: list[str] = []
    unnamed = 0
    for ticker in sorted(tickers):
        try:
            rows = history(db, ticker, days=30, allow_live=False)
        except Exception:
            rows = []
        last = max((row["date"] for row in rows if row.get("close") is not None and row.get("date")), default=None)
        if last is None:
            # A dev or test database simply has no prices; production must.
            if production:
                line = tr(f"{ticker} (none in 30 days)", f"{ticker} (keiner in 30 Tagen)")
            else:
                continue
        elif _business_days_between(last, now.date()) > PRICE_STALE_BUSINESS_DAYS:
            line = tr(f"{ticker} (last {last.isoformat()})", f"{ticker} (zuletzt {day(last)})")
        else:
            continue
        if ticker in own:
            stale.append(line)
        else:
            unnamed += 1
    if unnamed:
        stale.append(tr(f"{unnamed} held only by family accounts", f"{unnamed} nur in Familienkonten"))
    if stale:
        count = len(stale) + max(unnamed - 1, 0)
        benchmark_stale = any(s.startswith(PRICE_BENCHMARK + " ") for s in stale)
        items.append(AttentionItem(
            "prices-stale", "error" if benchmark_stale else "warning",
            tr(f"{count} price series {'are' if count > 1 else 'is'} out of date",
               f"{count} Kursreihe{'n' if count > 1 else ''} veraltet"),
            ", ".join(stale[:12]) + (" …" if len(stale) > 12 else "")
            + tr(". Values, the plan and the benchmark comparison use these closes.",
                 ". Werte, Plan und Vergleichsindex nutzen diese Schlusskurse."),
            "/settings/status#coverage", tr("View coverage", "Abdeckung ansehen"),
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
    _own_line_items(db, latest, items)
    errors = [r for r in latest.values() if r.verdict == "error" and r.action != "repulled"]
    warns = [r for r in latest.values() if r.verdict == "warn" and r.pattern != "spike"]
    if errors:
        items.append(AttentionItem(
            "prices-cross-check-error", "warning",
            tr(f"{len(errors)} stored price series disagree with a second provider",
               f"{len(errors)} gespeicherte Kursreihe(n) weichen von einem zweiten Anbieter ab"),
            ", ".join(f"{r.symbol} ({r.pattern}, {r.action})" for r in errors[:10])
            + tr(". A split or ×100 break no second check confirmed; returns computed from these series are suspect.",
                 ". Ein Split- oder ×100-Sprung wurde nicht bestätigt; Renditen aus diesen Reihen sind fraglich."),
            "/settings/status#coverage", tr("View coverage", "Abdeckung ansehen"),
        ))
    if len(warns) >= 5:
        items.append(AttentionItem(
            "prices-cross-check-warn", "info",
            tr(f"{len(warns)} stored price series drift from a second provider",
               f"{len(warns)} gespeicherte Kursreihen driften gegenüber einem zweiten Anbieter"),
            ", ".join(f"{r.symbol} ({r.pattern})" for r in warns[:10])
            + tr(". Usually a dividend the next weekly re-pull restates, or bars that stopped updating.",
                 ". Meist eine Dividende, die der nächste Wochenabruf nachträgt, oder Kurse, die nicht mehr aktualisiert werden."),
            "/settings/status#coverage", tr("View coverage", "Abdeckung ansehen"),
        ))


def _own_line_items(db: Session, latest: dict, items: list[AttentionItem]) -> None:
    """The nightly check fails on the benchmark or on something the owner holds: one such series is enough."""
    from app.foundation.data_backbone.cross_check import benchmarks, held_symbols
    from app.foundation.models.entities import User

    # Admins only: a family member's holdings are not the owner's to read here.
    owners = [i for (i,) in db.query(User.id).filter(User.role == "admin").all()]
    mine = set(benchmarks(db)) | held_symbols(db, owners)
    off = [
        r for r in latest.values()
        if r.symbol in mine and r.action != "repulled" and r.verdict in ("warn", "error")
        and r.pattern not in ("spike", "dividend_mismatch")
    ]
    if off:
        items.append(AttentionItem(
            "prices-cross-check-own", "warning",
            tr("Prices you rely on failed the nightly check",
               "Kurse, auf die es ankommt, haben die nächtliche Prüfung nicht bestanden"),
            ", ".join(f"{r.symbol} ({r.pattern})" for r in off[:10])
            + tr(". Benchmark or held series; missing_session means a trading day is absent here.",
                 ". Benchmark oder Bestand; missing_session heißt, dass hier ein Handelstag fehlt."),
            "/settings/status#coverage", tr("View coverage", "Abdeckung ansehen"),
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
            tr("News sentiment runs on a keyword list, not FinBERT", "Die Nachrichtenstimmung läuft über eine Stichwortliste, nicht FinBERT"),
            tr(f"{counts['lexicon']} articles of the last 3 days were scored by the fallback; the stock pages, reports and "
               "Discover ignore those labels. Install the worker's bert extra (pip install -e \".[bert]\") and restart "
               "quantfolio-worker.", f"{counts['lexicon']} Artikel der letzten 3 Tage wurden ersatzweise bewertet; "
               "Aktienseiten, Berichte und Discover ignorieren diese Bewertungen. Das bert-Extra des Dienstes "
               "installieren (pip install -e \".[bert]\") und quantfolio-worker neu starten."),
            "/settings/status", tr("View status", "Status ansehen"),
        ))


def _evidence_gate_items(db: Session, now: datetime, items: list[AttentionItem]) -> None:
    from app.foundation.factor_evidence import latest_evidence_gate

    gate = latest_evidence_gate(db)
    computed = _parse_dt(gate.get("computed_at")) if gate else None
    if gate is None or computed is None:
        return  # never run: the plan already says the satellite is locked
    if now - computed > EVIDENCE_GATE_MAX_AGE:
        items.append(AttentionItem(
            "evidence-gate-stale", "warning", tr("Evidence gate has not run this week", "Die Evidenzprüfung lief diese Woche nicht"),
            tr(f"Last verdict {computed.strftime('%Y-%m-%d')}. It regrades every Sunday; check the evidence_gate job.",
               f"Letztes Ergebnis {day(computed.date())}. Sie läuft jeden Sonntag; die Aufgabe evidence_gate prüfen."),
            "/settings/status#jobs", tr("View jobs", "Aufgaben ansehen"),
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
            "jobs-stuck", "warning", tr(f"{len(stuck)} job{'s' if len(stuck) > 1 else ''} running for over 6 hours",
                                 f"{len(stuck)} Aufgabe{'n laufen' if len(stuck) > 1 else ' läuft'} seit über 6 Stunden"),
            ", ".join(stuck) + tr(". A worker restart marks them failed and frees the next run.",
                                 ". Ein Neustart des Dienstes markiert sie als fehlgeschlagen und gibt den nächsten Lauf frei."),
            "/settings/status#jobs", tr("View jobs", "Aufgaben ansehen"),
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
            "jobs-overdue", "warning", tr(f"{len(overdue)} scheduled job{'s' if len(overdue) > 1 else ''} overdue",
                                 f"{len(overdue)} geplante Aufgabe{'n' if len(overdue) > 1 else ''} überfällig"),
            ", ".join(overdue) + tr(". The scheduler is running but did not start them on time.",
                                   ". Der Zeitplaner läuft, hat sie aber nicht rechtzeitig gestartet."),
            "/settings/status#jobs", tr("View jobs", "Aufgaben ansehen"),
        ))


def _disk_items(items: list[AttentionItem]) -> None:
    try:
        usage = shutil.disk_usage("/")
    except OSError:
        return
    free = usage.free / usage.total if usage.total else 1.0
    if free < DISK_WARN_FREE:
        items.append(AttentionItem(
            "disk-low", "error" if free < DISK_ERROR_FREE else "warning",
            tr("App server disk almost full", "Speicher des App-Servers fast voll"),
            tr(f"{free:.0%} free ({usage.free / 1e9:.1f} GB). Backups and price data stop when it is full.",
               f"{100 * free:.0f} % frei ({num(usage.free / 1e9, '.1f')} GB). Ist er voll, stoppen Sicherungen und Kursdaten."),
            "/settings/status", tr("View status", "Status ansehen"),
        ))


def _telegram_items(db: Session, items: list[AttentionItem]) -> None:
    """The self-check and the crash guard alert on Telegram; without a linked chat they reach only the bell."""
    if db.query(ApiKey.id).filter(ApiKey.service == "telegram").first() is None:
        items.append(AttentionItem(
            "telegram-missing", "warning", tr("Alerts have no Telegram bot", "Für Warnungen ist kein Telegram-Bot eingerichtet"),
            tr("The daily self-check and the crash guard send their alerts to Telegram. No bot token is saved, so they "
               "only reach the bell in this app.", "Der tägliche Selbsttest und der Crash-Wächter warnen über Telegram. Ohne "
               "gespeichertes Bot-Token erscheinen Warnungen nur an der Glocke in dieser App."),
            _page("notes_alerts", "telegram"), tr("Set up", "Einrichten"),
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
            "telegram-unlinked", "warning", tr("Telegram bot is not linked to you", "Der Telegram-Bot ist nicht mit Ihnen verknüpft"),
            tr("A bot token is saved, but no admin has linked a chat, so alerts only reach the bell. Generate a pairing "
               "code and send '/start CODE' to the bot.", "Ein Bot-Token ist gespeichert, aber kein Admin hat einen Chat "
               "verknüpft; Warnungen erscheinen nur an der Glocke. Code erzeugen und '/start CODE' an den Bot senden."),
            _page("notes_alerts", "telegram"), tr("Link", "Verknüpfen"),
        ))


def _alert_budget_items(db: Session, now: datetime, items: list[AttentionItem]) -> None:
    from app.foundation import alert_budget

    week = alert_budget.weekly(db, now=now)
    if week["over_budget"]:
        top = ", ".join(f"{k} {v}" for k, v in list(week["by_source"].items())[:3])
        items.append(AttentionItem(
            "alerts-over-budget", "info", tr("Many Telegram alerts this week", "Viele Telegram-Warnungen diese Woche"),
            tr(f"{week['total']} sent since Monday against a budget of {week['budget']} ({top}). Frequent pushes make "
               "people trade more; trim the noisiest source or raise the budget on purpose.",
               f"{week['total']} seit Montag bei einem Budget von {week['budget']} ({top}). Häufige Meldungen verleiten "
               "zum Handeln; die lauteste Quelle drosseln oder das Budget bewusst erhöhen."),
            _page("notes_alerts", "telegram"), tr("Open alert settings", "Warn-Einstellungen öffnen"),
        ))


def _error_items(db: Session, now: datetime, items: list[AttentionItem]) -> None:
    from app.foundation.app_errors import recent_errors

    errors = recent_errors(db, since=timedelta(days=1), now=now)
    if not errors:
        return
    # A row's count is since it was first seen, not per day, so the title counts
    # the distinct errors seen today and the detail labels the totals as such.
    distinct = len(errors)
    top = "; ".join(tr(f"{e['kind']} at {e['location']} ({e['count']}× in all)",
                       f"{e['kind']} in {e['location']} ({e['count']}× insgesamt)") for e in errors[:3])
    items.append(AttentionItem(
        "app-errors", "warning",
        tr(f"{distinct} unexpected error{'s' if distinct > 1 else ''} seen in the last day",
           f"{distinct} unerwartete{'r' if distinct == 1 else ''} Fehler am letzten Tag"),
        top + (" …" if distinct > 3 else ""),
        "/settings/status#errors", tr("View errors", "Fehler ansehen"),
    ))
