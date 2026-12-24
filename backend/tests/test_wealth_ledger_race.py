"""Two requests that open the app at once both mirror the depot into holdings; the loser must not 500."""
from decimal import Decimal

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.foundation import portfolio_service
from app.foundation.core.db import Base
from app.foundation.models.entities import ConnectedAccount, DkbAccount, DkbPosition, Holding, User


def test_sync_survives_a_concurrent_holding_insert(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path}/race.db", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = session()
    user = User(username="u", password_hash="x")
    db.add(user)
    db.flush()
    depot = DkbAccount(user_id=user.id, type="depot", balance=Decimal(0))
    db.add(depot)
    db.flush()
    db.add(DkbPosition(account_id=depot.id, isin="IE00B4L5Y983", name="World ETF", quantity=Decimal(3),
                       avg_buy_price=Decimal(90), current_price=Decimal(100), current_value=Decimal(300)))
    db.commit()
    portfolio_id = portfolio_service.main_portfolio(db, user.id).id
    user_id = user.id

    real = portfolio_service._evidenced_type
    raced = []

    def other_request_wins(asset, name):
        if not raced:
            raced.append(True)
            with session() as other:
                other.add(Holding(portfolio_id=portfolio_id, isin="IE00B4L5Y983", name="World ETF", asset_type="other",
                                  quantity=Decimal(3), currency="EUR", source="dkb_sync"))
                other.commit()
        return real(asset, name)

    monkeypatch.setattr(portfolio_service, "_evidenced_type", other_request_wins)
    portfolio_service.sync_dkb_to_wealth_ledger(db, user_id)

    holdings = db.query(Holding).filter(Holding.portfolio_id == portfolio_id).all()
    assert raced
    assert [(h.isin, h.quantity, h.avg_buy_price) for h in holdings] == [("IE00B4L5Y983", Decimal(3), Decimal(90))]


def test_sync_survives_a_concurrent_account_insert(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path}/race.db", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = session()
    user = User(username="u", password_hash="x")
    db.add(user)
    db.flush()
    db.add(DkbAccount(user_id=user.id, type="giro", iban="DE00TEST", balance=Decimal(5)))
    db.commit()
    user_id = user.id
    raced = []

    @event.listens_for(db, "before_flush")
    def other_request_wins(flushing, _context, _instances):
        if not raced and any(isinstance(row, ConnectedAccount) for row in flushing.new):
            raced.append(True)
            with session() as other:
                other.add(ConnectedAccount(user_id=user_id, source="dkb", external_id="DE00TEST", name="DKB GIRO",
                                           institution="DKB"))
                other.commit()

    portfolio_service.sync_dkb_to_wealth_ledger(db, user_id)

    assert raced
    assert [a.balance for a in db.query(ConnectedAccount).all()] == [Decimal(5)]
