"""index_currency_weights.sector_weights_json: an index's sector weights, from the same holdings file.

Revision ID: 0167_index_sector_weights
Revises: 0166_newswire_event_type
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0167_index_sector_weights"
down_revision = "0166_newswire_event_type"
branch_labels = None
depends_on = None


def _has_column() -> bool:
    return "sector_weights_json" in {c["name"] for c in sa.inspect(op.get_bind()).get_columns("index_currency_weights")}


def upgrade() -> None:
    if sa.inspect(op.get_bind()).has_table("index_currency_weights") and not _has_column():
        op.add_column("index_currency_weights", sa.Column("sector_weights_json", sa.JSON(), nullable=True))


def downgrade() -> None:
    if sa.inspect(op.get_bind()).has_table("index_currency_weights") and _has_column():
        with op.batch_alter_table("index_currency_weights") as batch:
            batch.drop_column("sector_weights_json")
