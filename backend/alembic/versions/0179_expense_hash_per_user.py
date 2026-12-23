"""expenses: the DKB dedupe hash is unique per user, not across users.

Two people with a joint account see the same booking; with a global unique
constraint the second person's sync failed as a whole.

Revision ID: 0179_expense_hash_per_user
Revises: 0178_auth_sessions
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0179_expense_hash_per_user"
down_revision = "0178_auth_sessions"
branch_labels = None
depends_on = None

_NEW = "uq_expenses_user_dkb_hash"
_OLD = "uq_expenses_dkb_dedupe_hash"
# Lets batch mode on SQLite name, and so drop, the unnamed constraint from 0001.
_NAMING = {"uq": "uq_%(table_name)s_%(column_0_name)s"}


def _uniques(columns: list[str]) -> list[str]:
    inspector = sa.inspect(op.get_bind())
    return [u["name"] or _OLD for u in inspector.get_unique_constraints("expenses") if u["column_names"] == columns]


def _swap(drop: list[str], name: str, columns: list[str]) -> None:
    with op.batch_alter_table("expenses", naming_convention=_NAMING) as batch:
        for old in drop:
            batch.drop_constraint(old, type_="unique")
        batch.create_unique_constraint(name, columns)


def upgrade() -> None:
    if _uniques(["user_id", "dkb_dedupe_hash"]):
        return
    _swap(_uniques(["dkb_dedupe_hash"]), _NEW, ["user_id", "dkb_dedupe_hash"])


def downgrade() -> None:
    # Fails if two users already hold the same booking; delete one of the rows first.
    if _uniques(["dkb_dedupe_hash"]):
        return
    _swap(_uniques(["user_id", "dkb_dedupe_hash"]), _OLD, ["dkb_dedupe_hash"])
