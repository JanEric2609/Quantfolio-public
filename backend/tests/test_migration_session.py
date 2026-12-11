"""``SET lock_timeout`` must not swallow alembic's commit (2026-12-11: 0167/0168 ran and rolled back)."""
from __future__ import annotations

import os
import tempfile
from unittest.mock import MagicMock

from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine

from app.foundation.core.migration_session import prepare_connection


def test_postgres_sets_the_lock_timeout_then_ends_the_transaction_it_opened():
    conn = MagicMock()
    conn.dialect.name = "postgresql"
    conn.in_transaction.return_value = False
    prepare_connection(conn)
    names = [c[0] for c in conn.method_calls if c[0] != "in_transaction"]
    assert names == ["exec_driver_sql", "commit"]  # the statement first, the commit after it
    assert "lock_timeout" in conn.exec_driver_sql.call_args[0][0]


def test_a_transaction_the_caller_opened_is_not_ended():
    conn = MagicMock()
    conn.dialect.name = "postgresql"
    conn.in_transaction.return_value = True  # e.g. engine.begin() around command.upgrade in the live-Postgres test
    prepare_connection(conn)
    conn.exec_driver_sql.assert_called_once()
    conn.commit.assert_not_called()


def test_other_databases_are_left_alone():
    conn = MagicMock()
    conn.dialect.name = "sqlite"
    prepare_connection(conn)
    assert conn.method_calls == []


def _migrate(setup) -> bool:
    """Run alembic's transaction block as Postgres does (transactional DDL); True when it committed."""
    engine = create_engine(f"sqlite:///{os.path.join(tempfile.mkdtemp(), 't.db')}")
    with engine.connect() as conn:
        setup(conn)
        with MigrationContext.configure(conn, opts={"transactional_ddl": True}).begin_transaction():
            conn.exec_driver_sql("create table migrated (x int)")
        return not conn.in_transaction()


def test_an_autobegun_statement_before_alembic_leaves_nothing_committed_unless_it_is_ended():
    def autobegin(conn):
        conn.exec_driver_sql("select 1")  # what SET lock_timeout does to a SQLAlchemy 2 connection

    def ended(conn):
        autobegin(conn)
        conn.commit()

    assert _migrate(autobegin) is False  # the bug: alembic never owned the transaction
    assert _migrate(ended) is True       # the fix
