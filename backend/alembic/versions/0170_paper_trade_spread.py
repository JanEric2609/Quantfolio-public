"""paper_trades.spread_bps: the half spread a paper fill price already includes.

Revision ID: 0170_paper_trade_spread
Revises: 0169_alert_log
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0170_paper_trade_spread"
down_revision = "0169_alert_log"
branch_labels = None
depends_on = None


def _has_column() -> bool:
    inspector = sa.inspect(op.get_bind())
    return inspector.has_table("paper_trades") and any(c["name"] == "spread_bps" for c in inspector.get_columns("paper_trades"))


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("paper_trades") and not _has_column():
        op.add_column("paper_trades", sa.Column("spread_bps", sa.Float, nullable=True))


def downgrade() -> None:
    if _has_column():
        with op.batch_alter_table("paper_trades") as batch:
            batch.drop_column("spread_bps")
