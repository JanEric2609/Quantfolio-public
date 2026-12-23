"""Mark instruments that were stored as "etf" only because nothing said what they are.

``instruments.upsert`` defaulted a new row to "etf" (2026-12-23), so many plain shares read as funds. A row with no
name and no ``assets`` evidence for its ISIN goes back to "unknown". Dry run by default; ``--apply`` writes.
Holdings and tax are not touched.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.foundation.models.entities import Asset, Instrument  # noqa: E402


def fix(db: Session, apply: bool) -> list[str]:
    """Keys of the rows changed (or that would be). Flushes, no commit."""
    funds = {isin for (isin,) in db.execute(select(Asset.isin).where(Asset.asset_type == "etf")) if isin}
    rows = db.scalars(select(Instrument).where(Instrument.asset_class == "etf").order_by(Instrument.key)).all()
    wrong = [r for r in rows if not r.name and r.isin not in funds and not r.proxy_for]
    if apply:
        for row in wrong:
            row.asset_class = "unknown"
        db.flush()
    return [r.key for r in wrong]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="write the change (default: only list it)")
    args = parser.parse_args()
    from app.foundation.core.db import SessionLocal

    with SessionLocal() as db:
        keys = fix(db, args.apply)
        if args.apply:
            db.commit()
    print("\n".join(keys))
    print(f"{len(keys)} rows {'set to unknown' if args.apply else 'would be set to unknown (dry run)'}")


if __name__ == "__main__":
    main()
