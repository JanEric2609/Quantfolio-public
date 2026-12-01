"""The unified signals read endpoint: signed-in only, read-only."""
from fastapi.testclient import TestClient


def test_recent_needs_a_session_and_is_read_only():
    from app.main import app

    assert TestClient(app).get("/api/signals/recent").status_code in (401, 403)
    assert not [r for r in app.routes if getattr(r, "path", "").startswith("/api/signals")
                and (getattr(r, "methods", set()) - {"GET", "HEAD"})]


def test_ticker_filter_joins_desk_and_paper_signals_and_labels_paper_books():
    from decimal import Decimal

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.foundation import book_signals
    from app.foundation.core.db import Base
    from app.foundation.models.entities import PaperPortfolio
    from app.interface.api.signals import recent

    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine, autoflush=False, autocommit=False)()
    pf = PaperPortfolio(user_id="u1", name="Mandate B", mandate="b")
    db.add(pf)
    db.flush()
    book_signals.record(db, strategy_id=f"paper:{pf.id}", isin="US67066G1040", ticker="NVDA", direction="long",
                        symbols={"yahoo": "NVDA"}, evidence_ref="paper_trades:1")
    book_signals.record(db, strategy_id="news_drift:cfd", isin="US67066G1040", ticker="NVDA", direction="short",
                        symbols={"yahoo": "NVDA"}, stop_price=Decimal("100"), evidence_ref="desk_positions:1")
    book_signals.record(db, strategy_id="x", isin=None, ticker="SPX", direction="long", evidence_ref="desk_positions:2")
    db.commit()
    out = recent(ticker="nvda", limit=10, user=None, db=db)["signals"]  # type: ignore[arg-type]
    assert {s["strategy_label"] for s in out} == {"Paper: Mandate B", "news drift cfd"}
    assert len(recent(ticker=None, limit=10, user=None, db=db)["signals"]) == 3  # type: ignore[arg-type]
