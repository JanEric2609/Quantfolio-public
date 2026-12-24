"""Two first loads of Home both mirror the same DKB position into holdings at once."""

from decimal import Decimal

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.foundation import portfolio_service
from app.foundation.core.db import Base
from app.foundation.models.entities import DkbAccount, DkbPosition, Holding, User


def test_a_concurrent_sync_that_wins_the_insert_is_not_an_error(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'race.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    make = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = make()
    user = User(username="u", password_hash="x")
    db.add(user)
    db.flush()
    account = DkbAccount(user_id=user.id, type="depot", iban="DE00DEPOT", balance=0)
    db.add(account)
    db.flush()
    db.add(DkbPosition(account_id=account.id, isin="IE00B4L5Y983", name="iShares Core MSCI World", quantity=Decimal("2")))
    db.commit()
    portfolio = portfolio_service.main_portfolio(db, user.id)

    real = portfolio_service._evidenced_type
    raced = []

    def other_request_first(asset, name):
        # Runs after this sync looked for existing rows and before it inserts its own.
        if not raced:
            raced.append(True)
            other = make()
            other.add(Holding(portfolio_id=portfolio.id, isin="IE00B4L5Y983", name="x", asset_type="etf",
                              quantity=Decimal("2"), currency="EUR", source="dkb_sync"))
            other.commit()
            other.close()
        return real(asset, name)

    monkeypatch.setattr(portfolio_service, "_evidenced_type", other_request_first)
    monkeypatch.setattr("app.foundation.portfolio.isin_resolver.resolve_isin_to_ticker", lambda *a, **k: {})

    result = portfolio_service.sync_dkb_positions_to_holdings(db, user.id)

    assert raced
    assert result["updated"] == 1
    assert db.query(Holding).filter(Holding.portfolio_id == portfolio.id).count() == 1
