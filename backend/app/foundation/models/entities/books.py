"""The instrument master table (roadmap C1): one row per tradable thing, shared by every layer.

Additive: nothing reads it to decide anything yet. The private deployment keeps its signal bus tables in
this module as well; the public tree carries the instrument table only.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.foundation.core.db_base import Base

from ._core import now_utc, uuid_pk


class Instrument(Base):
    """One tradable thing. ``key`` is the stable id used by signals (``isin:IE00B4L5Y983`` or ``sym:SPX``);
    ``symbols_json`` maps a venue (``yahoo``, ``t212``, ...) to its symbol; ``proxy_for`` names the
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
