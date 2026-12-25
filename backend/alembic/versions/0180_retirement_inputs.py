"""user_preferences: what a person entered for the retirement check.

Revision ID: 0180_retirement_inputs
Revises: 0179_expense_hash_per_user
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0180_retirement_inputs"
down_revision = "0179_expense_hash_per_user"
branch_labels = None
depends_on = None


def _has_column() -> bool:
    inspector = sa.inspect(op.get_bind())
    return any(c["name"] == "retirement_json" for c in inspector.get_columns("user_preferences"))


def upgrade() -> None:
    if not _has_column():
        op.add_column("user_preferences", sa.Column("retirement_json", sa.Text(), nullable=True))


def downgrade() -> None:
    if _has_column():
        with op.batch_alter_table("user_preferences") as batch:
            batch.drop_column("retirement_json")
