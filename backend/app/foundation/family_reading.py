"""What a family member can read of the news and of the Discover shortlist.

Both caches are filled from other people's portfolios too, so only rows that
say nothing about them leave here: news on the member's own symbols or from the general
market feeds, and the shortlist as bare names without scores, focus or reports.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from app.foundation.models.entities import DiscoverCandidate, DiscoverRun, NewsItem, User
from app.foundation.news import portfolio_symbols


def news(db: Session, user_id: str, *, limit: int = 40) -> list[dict[str, Any]]:
    mine = portfolio_symbols(db, user_id)
    rows = (
        db.query(NewsItem)
        .filter(NewsItem.published_at >= datetime.now(UTC) - timedelta(days=21))
        # A symbol-less row with a feed_ticker came from some holding's own feed.
        .filter(or_(NewsItem.ticker.in_(mine), and_(NewsItem.ticker.is_(None), NewsItem.feed_ticker.is_(None))))
        .order_by(NewsItem.published_at.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "title": r.title,
            "url": r.url if str(r.url or "").startswith("https://") else None,
            "source": r.source,
            "ticker": r.ticker,
            "published_at": r.published_at.isoformat() if r.published_at else None,
        }
        for r in rows
    ]


def ideas(db: Session) -> dict[str, Any]:
    """The names on the owner's latest finished Discover shortlist."""
    runs = (
        db.query(DiscoverRun)
        .join(User, DiscoverRun.user_id == User.id)
        .filter(User.role == "admin", DiscoverRun.status == "completed")
        .order_by(DiscoverRun.created_at.desc())
        .limit(10)
    )
    for run in runs:
        picks = (
            db.query(DiscoverCandidate)
            .filter(DiscoverCandidate.run_id == run.id, DiscoverCandidate.status == "shortlisted")
            .order_by(DiscoverCandidate.symbol)
            .all()
        )
        if picks:
            return {
                "as_of": (run.completed_at or run.created_at).date().isoformat(),
                "items": [{"symbol": c.symbol, "name": c.name} for c in picks],
            }
    return {"as_of": None, "items": []}
