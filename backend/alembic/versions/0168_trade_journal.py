"""trade_journal_entries: one line of why per real trade, scored later against MSCI World.

Revision ID: 0168_trade_journal
Revises: 0167_index_sector_weights
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0168_trade_journal"
down_revision = "0167_index_sector_weights"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("trade_journal_entries"):
        return
    op.create_table(
        "trade_journal_entries",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("activity_id", sa.String(36), sa.ForeignKey("activity_ledger_entries.id", ondelete="CASCADE"), nullable=False),
        sa.Column("why", sa.String(300), nullable=False),
        sa.Column("horizon_months", sa.Integer, nullable=False, server_default="12"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("user_id", "activity_id", name="uq_trade_journal_user_activity"),
    )
    op.create_index("ix_trade_journal_entries_user_id", "trade_journal_entries", ["user_id"])
    op.create_index("ix_trade_journal_entries_activity_id", "trade_journal_entries", ["activity_id"])


def downgrade() -> None:
    if sa.inspect(op.get_bind()).has_table("trade_journal_entries"):
        op.drop_table("trade_journal_entries")
