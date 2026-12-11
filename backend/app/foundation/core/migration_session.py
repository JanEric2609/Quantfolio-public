"""Session setup for ``alembic/env.py``, kept importable so it can be tested.

``SET lock_timeout`` on a SQLAlchemy 2 connection autobegins a transaction. Alembic's own
``context.begin_transaction()`` then sees one already open ("external"), does not own it and never commits:
every DDL statement of the run is rolled back when the connection closes, although each step was logged.
2026-12-11: 0167 and 0168 "ran", ``alembic_version`` stayed at 0166 and the deploy refused to restart.
"""
from __future__ import annotations

from sqlalchemy import Connection

LOCK_TIMEOUT = "60s"


def prepare_connection(connection: Connection) -> None:
    """Postgres only: fail fast behind an open transaction instead of queueing, then end the transaction it autobegan.

    The setting is session-level, so it survives the commit; alembic starts and commits its own transaction after.
    """
    if connection.dialect.name != "postgresql":
        return
    # Fail fast instead of queueing behind an open transaction (which would also block every query that arrives
    # after the ALTER TABLE); a failed deploy is retried, a silent 24-minute wait is not.
    # A caller that handed over a connection inside its own transaction (the live-Postgres migration test) owns
    # that transaction: it is not ours to end.
    ours = not connection.in_transaction()
    connection.exec_driver_sql(f"SET lock_timeout = '{LOCK_TIMEOUT}'")
    if ours:
        connection.commit()
