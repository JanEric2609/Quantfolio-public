"""user_preferences: language, simple/full interface and visible sections per user.

Additive only: one new table, no change to existing rows.

Revision ID: 0171_user_preferences
Revises: 0170_paper_trade_spread
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0171_user_preferences"
down_revision = "0170_paper_trade_spread"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("user_preferences"):
        op.create_table(
            "user_preferences",
            sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("language", sa.String(5), nullable=False, server_default="en"),
            sa.Column("ui_mode", sa.String(8), nullable=False, server_default="full"),
            sa.Column("sections_json", sa.Text, nullable=True),
            sa.Column("onboarded_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("user_preferences"):
        op.drop_table("user_preferences")
