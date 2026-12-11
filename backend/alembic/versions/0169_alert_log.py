"""alert_log: one row per Telegram alert sent, for the weekly alert budget.

Revision ID: 0169_alert_log
Revises: 0168_trade_journal
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0169_alert_log"
down_revision = "0168_trade_journal"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("alert_log"):
        return
    op.create_table(
        "alert_log",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_alert_log_created", "alert_log", ["created_at"])


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("alert_log"):
        op.drop_index("ix_alert_log_created", table_name="alert_log")
        op.drop_table("alert_log")
