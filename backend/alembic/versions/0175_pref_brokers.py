"""user_preferences.brokers_json: which banks or brokers a person says they use.

Additive only: one nullable column. It records the choice made in the setup
wizard and on the settings page; it does not connect anything by itself.

Revision ID: 0175_pref_brokers
Revises: 0174_knowledge_level
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0175_pref_brokers"
down_revision = "0174_knowledge_level"
branch_labels = None
depends_on = None


def _has_column() -> bool:
    inspector = sa.inspect(op.get_bind())
    return any(c["name"] == "brokers_json" for c in inspector.get_columns("user_preferences"))


def upgrade() -> None:
    if not _has_column():
        op.add_column("user_preferences", sa.Column("brokers_json", sa.Text(), nullable=True))


def downgrade() -> None:
    if _has_column():
        with op.batch_alter_table("user_preferences") as batch:
            batch.drop_column("brokers_json")
