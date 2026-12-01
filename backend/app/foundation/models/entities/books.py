"""Shared kernels of the unified book core (plan 2026-11-27, P1): the instrument master and the signal bus.

Both tables are additive. Producers dual-write; nothing reads them to decide anything yet.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, Index, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.foundation.core.db_base import Base
from ._core import now_utc, uuid_pk


class Instrument(Base):
    """One tradable thing. ``key`` is the stable id used by signals (``isin:IE00B4L5Y983`` or ``sym:SPX``);
    ``symbols_json`` maps a venue (``ibkr``, ``yahoo``, ``t212``, ``scalable``) to its symbol; ``proxy_for`` names the
    index an ETF stands in for."""

    __tablename__ = "instruments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_pk)
    key: Mapped[str] = mapped_column(String(48), unique=True, index=True)
    isin: Mapped[str | None] = mapped_column(String(12), nullable=True, unique=True, index=True)
    name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    asset_class: Mapped[str] = mapped_column(String(16), default="etf")
    currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    symbols_json: Mapped[str] = mapped_column(Text, default="{}")
    proxy_for: Mapped[str | None] = mapped_column(String(48), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)


class Signal(Base):
    """One signal from one strategy: direction and conviction on an instrument, with optional stop and target.
    ``evidence_ref`` points at the producing row (``desk_positions:<id>``)."""

    __tablename__ = "signals"
    __table_args__ = (Index("ix_signals_strategy_ts", "strategy_id", "ts"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_pk)
    strategy_id: Mapped[str] = mapped_column(String(48), index=True)
    instrument_key: Mapped[str] = mapped_column(String(48), index=True)
    direction: Mapped[str] = mapped_column(String(8))  # long | short | flat
    conviction: Mapped[Decimal] = mapped_column(Numeric(6, 4), default=Decimal(0))  # 0..1
    horizon_days: Mapped[int | None] = mapped_column(nullable=True)
    stop_price: Mapped[Decimal | None] = mapped_column(Numeric(20, 6), nullable=True)
    target_price: Mapped[Decimal | None] = mapped_column(Numeric(20, 6), nullable=True)
    evidence_ref: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
