"""One row per sign-in (roadmap L-U4): the idle timeout, the session list and "sign out everywhere".

The token carries the row's id as ``sid``. A deleted row or one idle for too long ends that sign-in. Tokens
issued before this existed carry no ``sid`` and stay valid until their own expiry (at most a day). No IP
address is stored, only a coarse device name.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.foundation.core.config import get_settings
from app.foundation.models.entities import LoginSession

#: ``last_seen_at`` is written at most this often, so a page of requests costs one write.
TOUCH_AFTER = timedelta(minutes=5)


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def device_name(user_agent: str | None) -> str:
    """"Chrome on Windows" and the like; enough to tell one's own devices apart."""
    ua = user_agent or ""
    browser = next((name for mark, name in (("Edg/", "Edge"), ("Firefox/", "Firefox"), ("Chrome/", "Chrome"),
                                            ("Safari/", "Safari")) if mark in ua), "Browser")
    system = next((name for mark, name in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"),
                                           ("Windows", "Windows"), ("Mac OS", "Mac"), ("Linux", "Linux"))
                   if mark in ua), None)
    return f"{browser} on {system}" if system else browser


def _cutoffs(now: datetime) -> tuple[datetime, datetime | None]:
    """(created before this is expired, last seen before this is idle or None when idling is off)."""
    settings = get_settings()
    idle = settings.session_idle_hours
    return (now - timedelta(hours=settings.jwt_expiry_hours),
            now - timedelta(hours=idle) if idle > 0 else None)


def _dead(row: LoginSession, now: datetime) -> bool:
    born, idle = _cutoffs(now)
    return _aware(row.created_at) <= born or (idle is not None and _aware(row.last_seen_at) <= idle)


def start(db: Session, user_id: str, user_agent: str | None, now: datetime | None = None) -> str:
    now = now or datetime.now(UTC)
    for row in db.query(LoginSession).filter(LoginSession.user_id == user_id).all():
        if _dead(row, now):
            db.delete(row)
    row = LoginSession(user_id=user_id, device=device_name(user_agent), created_at=now, last_seen_at=now)
    db.add(row)
    db.commit()
    return row.id


def check(db: Session, user_id: str, sid: str, now: datetime | None = None) -> bool:
    """True while the sign-in is alive; keeps its ``last_seen_at`` fresh."""
    now = now or datetime.now(UTC)
    row = db.get(LoginSession, sid)
    if row is None or row.user_id != user_id or _dead(row, now):
        return False
    if now - _aware(row.last_seen_at) >= TOUCH_AFTER:
        row.last_seen_at = now
        db.commit()
    return True


def listing(db: Session, user_id: str, current: str | None, now: datetime | None = None) -> list[dict]:
    now = now or datetime.now(UTC)
    rows = db.query(LoginSession).filter(LoginSession.user_id == user_id).order_by(
        LoginSession.last_seen_at.desc()).all()
    return [{"id": r.id, "device": r.device, "created_at": _aware(r.created_at), "last_seen_at": _aware(r.last_seen_at),
             "current": r.id == current} for r in rows if not _dead(r, now)]


def end(db: Session, user_id: str, sid: str) -> None:
    db.query(LoginSession).filter(LoginSession.user_id == user_id, LoginSession.id == sid).delete(
        synchronize_session=False)
    db.commit()


def end_all(db: Session, user_id: str) -> None:
    """Delete every row. The caller bumps ``session_version``, which also ends tokens without a row."""
    db.query(LoginSession).filter(LoginSession.user_id == user_id).delete(synchronize_session=False)
