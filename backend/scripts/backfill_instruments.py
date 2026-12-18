"""One-time backfill: fill the ``instruments`` table from the ``assets`` registry (roadmap C1, step 1).

One row per ISIN (the EUR listing is picked, as everywhere else) and one per symbol-only asset, with the
Yahoo symbol and, where Trading 212 lists the ISIN, its ticker. Nothing reads the table yet, so this changes no
figure. Idempotent. Dry-run by default: prints how many instruments it would create or refresh, then rolls
back. Pass --apply to commit. Run manually; it is not part of any migration or scheduled job.

Usage (run from backend/):
    .venv/bin/python scripts/backfill_instruments.py            # dry run
    .venv/bin/python scripts/backfill_instruments.py --apply    # writes
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import sqlalchemy as sa

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.foundation import instruments  # noqa: E402
from app.foundation.core.db import SessionLocal  # noqa: E402
from app.foundation.models.entities import Instrument  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Write changes (default: dry run).")
    args = parser.parse_args()

    db = SessionLocal()
    try:
        if not sa.inspect(db.get_bind()).has_table("instruments"):
            print("The instruments table does not exist yet: run `alembic upgrade head` first.")
            sys.exit(1)
        before = db.query(Instrument).count()
        touched = instruments.backfill_from_registry(db)
        after = db.query(Instrument).count()
        print(f"{touched} instruments read from the registry; {after - before} new, {before} already there.")
        if args.apply:
            db.commit()
            print("Committed.")
        else:
            db.rollback()
            print("Dry run: nothing written. Re-run with --apply to write.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
