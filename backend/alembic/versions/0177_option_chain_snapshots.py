"""option_chain_snapshots: nightly liquid option quotes of about ten names, for a later smile fit.

Additive only: one new table.

Revision ID: 0177_option_chain_snapshots
Revises: 0176_user_dkb_credentials
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0177_option_chain_snapshots"
down_revision = "0176_user_dkb_credentials"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("option_chain_snapshots"):
        return
    op.create_table(
        "option_chain_snapshots",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("as_of", sa.Date(), nullable=False),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("spot", sa.Float(), nullable=True),
        sa.Column("rows_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("as_of", "symbol", name="uq_option_chain_snapshot"),
    )
    op.create_index("ix_option_chain_snapshots_as_of", "option_chain_snapshots", ["as_of"])


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("option_chain_snapshots"):
        op.drop_table("option_chain_snapshots")
