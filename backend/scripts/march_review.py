"""Print the desk cells as the March 2027 look reads them (docs/march-2027-reading-rules.md). Read-only.

Usage (on the app host, with the production DATABASE_URL): ``python scripts/march_review.py``
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.decision.desk import desk_cell_report  # noqa: E402
from app.foundation.core.db import SessionLocal  # noqa: E402


def main() -> None:
    with SessionLocal() as db:
        print(desk_cell_report(db))


if __name__ == "__main__":
    main()
