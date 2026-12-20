"""user_dkb_credentials: each family member's own encrypted DKB login.

Additive only: one new table. The login blob is encrypted by SecretBox in the
application; the database never sees the PIN in clear.

Revision ID: 0176_user_dkb_credentials
Revises: 0175_pref_brokers
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0176_user_dkb_credentials"
down_revision = "0175_pref_brokers"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("user_dkb_credentials"):
        return
    op.create_table(
        "user_dkb_credentials",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("secret_enc", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_user_dkb_credentials_user_id", "user_dkb_credentials", ["user_id"], unique=True)


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("user_dkb_credentials"):
        op.drop_table("user_dkb_credentials")
