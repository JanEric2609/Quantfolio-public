"""invites: single-use invite links for new accounts.

Additive only: one new table.

Revision ID: 0173_invites
Revises: 0172_instruments
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0173_invites"
down_revision = "0172_instruments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("invites"):
        op.create_table(
            "invites",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("token_hash", sa.String(64), nullable=False),
            sa.Column("language", sa.String(5), nullable=False, server_default="de"),
            sa.Column("label", sa.String(80), nullable=True),
            sa.Column("created_by", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("used_by", sa.String(36), nullable=True),
        )
        op.create_index("ix_invites_token_hash", "invites", ["token_hash"], unique=True)


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("invites"):
        op.drop_table("invites")
