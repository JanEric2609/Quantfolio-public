"""news_wire_items: event_type and about_symbols (shadow data for the per-type price reaction).

Revision ID: 0166_newswire_event_type
Revises: 0161_pdmr_transactions
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0166_newswire_event_type"
down_revision = "0161_pdmr_transactions"
branch_labels = None
depends_on = None


def _columns() -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns("news_wire_items")}


def upgrade() -> None:
    if not sa.inspect(op.get_bind()).has_table("news_wire_items"):
        return
    cols = _columns()
    if "event_type" not in cols:
        op.add_column("news_wire_items", sa.Column("event_type", sa.String(16), nullable=True))
        op.create_index("ix_news_wire_items_event_type", "news_wire_items", ["event_type"])
    if "about_symbols" not in cols:
        op.add_column("news_wire_items", sa.Column("about_symbols", sa.Boolean, nullable=True))


def downgrade() -> None:
    if not sa.inspect(op.get_bind()).has_table("news_wire_items"):
        return
    cols = _columns()
    with op.batch_alter_table("news_wire_items") as batch:
        if "event_type" in cols:
            batch.drop_index("ix_news_wire_items_event_type")
            batch.drop_column("event_type")
        if "about_symbols" in cols:
            batch.drop_column("about_symbols")
