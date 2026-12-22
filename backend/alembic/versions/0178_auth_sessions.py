"""auth_sessions: one row per sign-in, for the idle timeout and the session list.

Additive only: one new table. Sign-ins made before this exists keep working until their token runs out.

Revision ID: 0178_auth_sessions
Revises: 0177_option_chain_snapshots
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0178_auth_sessions"
down_revision = "0177_option_chain_snapshots"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("auth_sessions"):
        return
    op.create_table(
        "auth_sessions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("device", sa.String(80), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_auth_sessions_user_id", "auth_sessions", ["user_id"])


def downgrade() -> None:
    if sa.inspect(op.get_bind()).has_table("auth_sessions"):
        op.drop_table("auth_sessions")
