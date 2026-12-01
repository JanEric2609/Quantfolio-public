"""instruments and signals: the instrument master and the signal bus (additive).

Revision ID: 0165_instruments_signals
Revises: 0161_pdmr_transactions
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0165_instruments_signals"
down_revision = "0161_pdmr_transactions"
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
    if not inspector.has_table("signals"):
        op.create_table(
            "signals",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("strategy_id", sa.String(48), nullable=False),
            sa.Column("instrument_key", sa.String(48), nullable=False),
            sa.Column("direction", sa.String(8), nullable=False),
            sa.Column("conviction", sa.Numeric(6, 4), nullable=False),
            sa.Column("horizon_days", sa.Integer, nullable=True),
            sa.Column("stop_price", sa.Numeric(20, 6), nullable=True),
            sa.Column("target_price", sa.Numeric(20, 6), nullable=True),
            sa.Column("evidence_ref", sa.String(64), nullable=True),
            sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_signals_strategy_id", "signals", ["strategy_id"])
        op.create_index("ix_signals_instrument_key", "signals", ["instrument_key"])
        op.create_index("ix_signals_strategy_ts", "signals", ["strategy_id", "ts"])
        op.create_index("ix_signals_evidence_ref", "signals", ["evidence_ref"], unique=True)


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("signals"):
        op.drop_table("signals")
    if inspector.has_table("instruments"):
        op.drop_table("instruments")
