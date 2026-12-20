"""A family member's own DKB login, stored encrypted (one row per user).

Rules: only SecretBox encrypts; nothing here is logged or returned by an API;
every function takes the user id and touches only that user's row.
"""
from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from app.foundation.core.security import SecretBox
from app.foundation.models.entities import UserDkbCredential


def _row(db: Session, user_id: str) -> UserDkbCredential | None:
    return db.query(UserDkbCredential).filter(UserDkbCredential.user_id == user_id).first()


def _load(db: Session, user_id: str) -> dict[str, Any] | None:
    row = _row(db, user_id)
    if row is None:
        return None
    try:
        data = json.loads(SecretBox.from_settings().decrypt(row.secret_enc))
    except Exception:  # unreadable blob (key changed): treat as not connected
        return None
    return data if isinstance(data, dict) else None


def _store(db: Session, user_id: str, data: dict[str, Any]) -> None:
    token = SecretBox.from_settings().encrypt(json.dumps(data))
    row = _row(db, user_id)
    if row is None:
        db.add(UserDkbCredential(user_id=user_id, secret_enc=token))
    else:
        row.secret_enc = token
    db.commit()


def has(db: Session, user_id: str) -> bool:
    data = _load(db, user_id)
    return bool(data and data.get("username") and data.get("pin"))


def save(db: Session, user_id: str, username: str, pin: str) -> None:
    """Save or replace the login. A new login starts without a FinTS system id."""
    _store(db, user_id, {"username": username.strip(), "pin": pin})


def load(db: Session, user_id: str) -> tuple[str, dict[str, Any]] | None:
    """Same shape as ``get_secret(db, "dkb")``: (pin, meta) or None."""
    data = _load(db, user_id)
    if not data or not data.get("username") or not data.get("pin"):
        return None
    meta = {k: v for k, v in data.items() if k != "pin" and v}
    return str(data["pin"]), meta


def set_system_id(db: Session, user_id: str, key: str, system_id: str) -> None:
    data = _load(db, user_id)
    if data is None:
        return
    data[key] = system_id
    _store(db, user_id, data)


def remove(db: Session, user_id: str) -> bool:
    row = _row(db, user_id)
    if row is None:
        return False
    db.delete(row)
    db.commit()
    return True
