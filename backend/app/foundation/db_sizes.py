"""How big the database is and which tables grow (roadmap L2): measure before optimising.

PostgreSQL reports the on-disk size of every table (data and indexes) and the live row estimate; SQLite (tests and the
demo) reports exact row counts and the file size. Read only; the Status page shows the largest few.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

TOP = 12


def _pg(db: Session, limit: int) -> dict[str, Any]:
    rows = db.execute(
        text(
            "SELECT relname, n_live_tup, pg_total_relation_size(relid) FROM pg_stat_user_tables "
            "ORDER BY pg_total_relation_size(relid) DESC LIMIT :n"
        ),
        {"n": limit},
    ).all()
    total = db.execute(text("SELECT pg_database_size(current_database())")).scalar()
    return {
        "engine": "postgresql", "total_bytes": int(total or 0),
        "tables": [{"name": str(n), "rows": int(r or 0), "bytes": int(b or 0)} for n, r, b in rows],
    }


def _sqlite(db: Session, limit: int) -> dict[str, Any]:
    names = [r[0] for r in db.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")).all()]
    counts = [(n, int(db.execute(text(f'SELECT COUNT(*) FROM "{n}"')).scalar() or 0)) for n in names]  # noqa: S608 - names come from sqlite_master
    counts.sort(key=lambda kv: -kv[1])
    pages = int(db.execute(text("PRAGMA page_count")).scalar() or 0)
    size = int(db.execute(text("PRAGMA page_size")).scalar() or 0)
    return {
        "engine": "sqlite", "total_bytes": pages * size,
        "tables": [{"name": n, "rows": c, "bytes": None} for n, c in counts[:limit]],
    }


def table_sizes(db: Session, limit: int = TOP) -> dict[str, Any]:
    """The database's total size and its *limit* largest tables."""
    bind = db.get_bind()
    out = _pg(db, limit) if bind.dialect.name == "postgresql" else _sqlite(db, limit)
    return {**out, "note": "Measure first: a table is only worth optimising when it is large and still growing."}
