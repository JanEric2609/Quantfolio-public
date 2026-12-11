"""What the half-spread would have cost on the paper trades already booked at the quote (roadmap C3).

Read-only: for each paper portfolio, the sum of value x half-spread over its trades that carry no ``spread_bps``,
against the book's baseline value. Run before and after the change to see the drag the new fills add.
    DATABASE_URL=... python scripts/paper_spread_impact.py
"""
from __future__ import annotations

from app.decision.paper_portfolio import fill_spread_bps
from app.foundation.core.db import SessionLocal
from app.foundation.models.entities import PaperPortfolio, PaperTrade


def main() -> None:
    with SessionLocal() as db:
        for p in db.query(PaperPortfolio).order_by(PaperPortfolio.name):
            cost = 0.0
            n = 0
            for t in db.query(PaperTrade).filter(PaperTrade.portfolio_id == p.id, PaperTrade.spread_bps.is_(None)):
                cost += float(t.value) * fill_spread_bps(db, t.ticker, t.isin) / 10_000.0
                n += 1
            base = float(p.baseline_value or 0)
            share = f"{cost / base:.2%}" if base else "n/a"
            print(f"{p.name:<28} {n:>4} trades at the quote, spread would have cost EUR {cost:8.2f} ({share} of baseline)")


if __name__ == "__main__":
    main()
