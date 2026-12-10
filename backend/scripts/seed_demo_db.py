"""Seed a demo database with an invented book, so the app can be looked at without any bank or broker.

Everything here is made up: one user, one depot with five positions and a cash balance. The numbers are round,
the quantities and prices are invented, and nothing is read from or written to a real account. Refuses to touch
anything but a SQLite file.

    export DATABASE_URL=sqlite:////tmp/demo.db
    .venv/bin/alembic upgrade head
    DEMO_PASSWORD=choose-a-password-12 .venv/bin/python scripts/seed_demo_db.py
    APP_ENV=local .venv/bin/uvicorn app.main:app      # log in as "demo"
"""
from __future__ import annotations

import os
import pathlib
import sys
from decimal import Decimal

_BACKEND_DIR = pathlib.Path(__file__).resolve().parent.parent
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

# (ISIN, ticker, name, quantity, price in EUR) - a plain world-ETF core with a small satellite. Invented amounts.
DEMO_POSITIONS: list[tuple[str, str, str, str, str]] = [
    ("IE00B4L5Y983", "EUNL.DE", "iShares Core MSCI World UCITS ETF", "180", "100.00"),
    ("IE00BKM4GZ66", "EIMI.DE", "iShares Core MSCI EM IMI UCITS ETF", "120", "34.00"),
    ("IE00B3XXRP09", "VUSA.DE", "Vanguard S&P 500 UCITS ETF", "40", "95.00"),
    ("US0378331005", "AAPL", "Apple Inc.", "12", "190.00"),
    ("DE0007164600", "SAP.DE", "SAP SE", "10", "230.00"),
]
DEMO_CASH = Decimal(2500)


def seed(db, username: str, password: str) -> int:
    from app.foundation.core.security import hash_password
    from app.foundation.models.entities import DkbAccount, DkbPosition, User

    user = db.query(User).filter(User.username == username).one_or_none()
    if user is None:
        user = User(username=username, password_hash=hash_password(password), role="admin")
        db.add(user)
    else:
        user.password_hash = hash_password(password)
    db.flush()
    depot = db.query(DkbAccount).filter(DkbAccount.user_id == user.id, DkbAccount.type == "depot").first()
    if depot is None:
        depot = DkbAccount(user_id=user.id, type="depot", balance=DEMO_CASH)
        db.add(depot)
        db.flush()
    depot.balance = DEMO_CASH  # a re-seed resets the cash too
    db.query(DkbPosition).filter(DkbPosition.account_id == depot.id).delete()
    for isin, ticker, name, qty, price in DEMO_POSITIONS:
        q, p = Decimal(qty), Decimal(price)
        db.add(DkbPosition(account_id=depot.id, isin=isin, ticker=ticker, name=name, quantity=q,
                           avg_buy_price=p * Decimal("0.9"), current_price=p, current_value=q * p))
    db.commit()
    return len(DEMO_POSITIONS)


def main() -> int:
    url = os.environ.get("DATABASE_URL", "")
    if not url.startswith("sqlite:///"):
        print(f"refusing to seed {url!r}: the demo seed only writes to a SQLite file", file=sys.stderr)
        return 2
    password = os.environ.get("DEMO_PASSWORD", "")
    if len(password) < 12:
        print("DEMO_PASSWORD must be at least 12 characters", file=sys.stderr)
        return 2

    from app.foundation.core.db import SessionLocal

    with SessionLocal() as db:
        n = seed(db, os.environ.get("DEMO_USER", "demo"), password)
    print(f"seeded the demo user with {n} invented positions")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
