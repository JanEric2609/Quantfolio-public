"""Notification dispatcher for nudges and alerts.

Routes nudge notifications to: bell (in-app), telegram.
Bell notifications persist as dedicated ``Notification`` rows
(re-homed from the old review inbox per audit-fixes-2026-08 todo 7).
"""

import json
import logging
from typing import Literal

from sqlalchemy.orm import Session

from app.foundation import alert_budget
from app.foundation.models.entities import Notification, Nudge, User

logger = logging.getLogger(__name__)


def create_notification(
    db: Session,
    user_id: str,
    source: str,
    title: str,
    body: str | None = None,
    severity: str = "info",
    href: str | None = None,
) -> Notification:
    """Persist an in-app bell notification and return the created row.

    Shared writer for the bell channel and later notification emitters
    (dkb diagnostics, verification, ...).
    """
    row = Notification(
        user_id=user_id,
        source=source,
        title=title,
        body=body,
        severity=severity,
        href=href,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def send_notification(
    db: Session,
    user_id: str,
    channel: Literal["bell", "telegram"],
    nudge: Nudge,
) -> bool:
    """Route nudge to notification channel.

    Args:
        db: Database session
        user_id: User ID
        channel: Notification channel ("bell" or "telegram")
        nudge: Nudge object to send

    Returns:
        True if sent successfully, False otherwise
    """
    try:
        if channel == "bell":
            return _send_bell(db, user_id, nudge)
        elif channel == "telegram":
            return _send_telegram(db, user_id, nudge)
        else:
            logger.warning(f"Unknown notification channel: {channel}")
            return False
    except Exception as e:
        logger.error(f"Failed to send {channel} notification: {e}")
        return False


def _send_bell(db: Session, user_id: str, nudge: Nudge) -> bool:
    """Send in-app bell notification as a dedicated Notification row.

    Appears in the NotificationCenter bell popover. Payload details remain
    available via the email/telegram channels; the bell keeps title+severity.
    """
    try:
        create_notification(
            db,
            user_id,
            source="nudge",
            title=_format_nudge_message(nudge),
            severity=nudge.severity,
        )
        logger.info(f"Bell notification sent to {user_id}: {nudge.id}")
        return True
    except Exception as e:
        logger.error(f"Bell notification failed: {e}")
        return False


def _send_telegram(db: Session, user_id: str, nudge: Nudge) -> bool:
    """Send Telegram notification via the linked TelegramAccount, if any."""
    from app.foundation.telegram_bot import get_linked_account, send_telegram_message

    account = get_linked_account(db, user_id)
    if account is None:
        logger.info("Telegram notification skipped: user %s has no linked Telegram account", user_id)
        return False
    delivered = send_telegram_message(db, account.chat_id, _format_nudge_message(nudge))
    if delivered:
        alert_budget.record(db, str(nudge.source)[:32])
    return delivered


def _format_nudge_message(nudge: Nudge) -> str:
    """Format nudge as a short in-app message."""
    payload = json.loads(nudge.payload_json) if isinstance(nudge.payload_json, str) else nudge.payload_json
    source = nudge.source.replace("_", " ").title()

    if nudge.source == "high_conviction_recommendation":
        return f"High-conviction recommendation for {payload.get('symbol', '?')} (conviction: {payload.get('conviction', 0):.1%})"
    elif nudge.source == "regime_change":
        return f"Market regime changed to {payload.get('new_regime', '?')}"
    elif nudge.source == "drift_breach":
        return "Shadow portfolio diverged from real portfolio"
    elif nudge.source == "dkb_sync_error":
        return f"DKB sync failed: {payload.get('error', '?')}"
    elif nudge.source == "provider_health_drop":
        return f"Provider health degraded: {payload.get('provider', '?')}"
    elif nudge.source == "job_failure":
        return f"Scheduled job failed: {payload.get('job_name', '?')}"
    elif nudge.source == "budget_threshold":
        return f"{payload.get('category_name', 'A category')} envelope is at {payload.get('label', '?')} of its budget"
    else:
        return source


def alert_owners(
    db: Session,
    *,
    source: str,
    title: str,
    telegram_text: str | None,
    body: str | None = None,
    severity: str = "warning",
    href: str | None = None,
    bell: bool = True,
) -> bool:
    """Tell every admin: a Telegram message to a linked chat and (``bell``) an in-app notification.

    ``telegram_text`` None sends no Telegram message. Returns True when at
    least one Telegram message went out. Used by the daily self-check and the
    crash guard, whose alerts are about the whole installation, not one user.
    """
    from app.foundation.models.entities import TelegramAccount
    from app.foundation.telegram_bot import send_telegram_message

    sent = False
    for admin in db.query(User).filter(User.role == "admin").all():
        if telegram_text:
            account = db.query(TelegramAccount).filter(TelegramAccount.user_id == admin.id).first()
            if account is not None and account.chat_id:
                delivered = send_telegram_message(db, str(account.chat_id), telegram_text)
                if delivered:
                    alert_budget.record(db, source)
                sent = delivered or sent
        if bell:
            create_notification(db, admin.id, source, title, body=body, severity=severity, href=href)
    return sent


def alert_user(
    db: Session,
    user_id: str,
    *,
    source: str,
    title: str,
    telegram_text: str | None,
    body: str | None = None,
    severity: str = "info",
    href: str | None = None,
) -> bool:
    """Tell one user: a Telegram message to their linked chat and an in-app notification.

    The per-user counterpart of :func:`alert_owners`, for news about that
    user's own book (a retired mandate). Returns True when Telegram sent.
    """
    from app.foundation.telegram_bot import get_linked_account, send_telegram_message

    sent = False
    if telegram_text:
        account = get_linked_account(db, user_id)
        if account is not None and account.chat_id:
            sent = send_telegram_message(db, str(account.chat_id), telegram_text)
            if sent:
                alert_budget.record(db, source)
    create_notification(db, user_id, source, title, body=body, severity=severity, href=href)
    return sent
