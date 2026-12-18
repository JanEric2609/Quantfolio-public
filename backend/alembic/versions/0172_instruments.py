"""instruments: the instrument master table (additive; nothing reads it yet).

Revision ID: 0172_instruments
Revises: 0171_user_preferences
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0172_instruments"
down_revision = "0171_user_preferences"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("instruments"):
        op.create_table(
            "instruments",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("key", sa.String(48), nullable=False),
            sa.Column("isin", sa.String(12), nullable=True),
            sa.Column("name", sa.String(120), nullable=True),
            sa.Column("asset_class", sa.String(16), nullable=False),
            sa.Column("currency", sa.String(3), nullable=True),
            sa.Column("symbols_json", sa.Text, nullable=False),
            sa.Column("proxy_for", sa.String(48), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_instruments_key", "instruments", ["key"], unique=True)
        op.create_index("ix_instruments_isin", "instruments", ["isin"], unique=True)


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("instruments"):
        op.drop_table("instruments")
