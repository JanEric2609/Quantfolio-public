"""user_preferences.knowledge_level: how deep explanations go for this person.

Additive only: one nullable column; no change to existing rows (the default
comes from the role in ``foundation/family.py``).

Revision ID: 0174_knowledge_level
Revises: 0173_invites
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0174_knowledge_level"
down_revision = "0173_invites"
branch_labels = None
depends_on = None


def _has_column() -> bool:
    inspector = sa.inspect(op.get_bind())
    return any(c["name"] == "knowledge_level" for c in inspector.get_columns("user_preferences"))


def upgrade() -> None:
    if not _has_column():
        op.add_column("user_preferences", sa.Column("knowledge_level", sa.String(10), nullable=True))


def downgrade() -> None:
    if _has_column():
        with op.batch_alter_table("user_preferences") as batch:
            batch.drop_column("knowledge_level")
