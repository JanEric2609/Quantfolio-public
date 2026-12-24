"""The owner's forward-looking views count holdings typed in by hand, not only what a bank or broker reports."""
from __future__ import annotations

from decimal import Decimal

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.foundation.core.db import Base
from app.foundation.models.entities import Holding, User
from app.foundation.portfolio_service import main_portfolio
from app.foundation.wealth_planner import book_plan_inputs
from app.lab.risk_forecast.service import _Closes, book_targets


def _memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


def _owner_with_a_typed_holding():
    db = _memory_db()
    user = User(username="owner", password_hash="x")
    db.add(user)
    db.commit()
    db.add(Holding(portfolio_id=main_portfolio(db, user.id).id, name="World", ticker="EUNL.DE", isin="IE00B4L5Y983",
                   quantity=Decimal("10"), avg_buy_price=Decimal("100"), asset_type="etf"))
    db.commit()
    return db, user.id


def test_the_projection_starts_from_the_typed_holdings_too():
    db, user_id = _owner_with_a_typed_holding()
    inputs, _source = book_plan_inputs(db, user_id, years=5, volatility=0.15)
    assert inputs.start_value == 1000.0


def test_the_volatility_forecast_covers_a_typed_book():
    db, user_id = _owner_with_a_typed_holding()
    (target,) = book_targets(db, _Closes(db))
    assert target.unpriced == 1.0
