import pytest

from app.decision import paper_portfolio, trade_check
from app.decision.paper_portfolio import fill_spread_bps
from app.foundation import costs
from app.foundation.broker_fees import HALF_SPREAD_BPS


@pytest.mark.parametrize("kind", ["etf", "fund", "bond", "money_market", "ETF", "equity_etf", "bond_fund"])
def test_funds_pay_the_etf_spread(kind):
    assert costs.is_fund(kind)
    assert costs.half_spread_bps(kind) == HALF_SPREAD_BPS["etf"]


@pytest.mark.parametrize("kind", ["stock", "equity", "derivative", "", None, "unknown"])
def test_everything_else_pays_the_stock_spread(kind):
    assert not costs.is_fund(kind)
    assert costs.half_spread_bps(kind) == HALF_SPREAD_BPS["stock"]


def test_half_spread_eur_and_trade_cost():
    assert costs.half_spread_eur(10_000, "stock") == pytest.approx(10.0)
    assert costs.half_spread_eur(10_000, "etf") == pytest.approx(5.0)
    c = costs.trade_cost(2_000, "etf", fee_eur=1.0, tax_eur=3.0)
    assert (c.fee_eur, c.tax_eur) == (1.0, 3.0)
    assert c.spread_eur == pytest.approx(1.0)
    assert c.total_eur == pytest.approx(5.0)


def test_trade_check_uses_the_shared_rule():
    for kind in ("etf", "bond", "stock", None):
        assert trade_check._is_etf(kind) is costs.is_fund(kind)
        assert trade_check.half_spread_eur(1_000, kind) == costs.half_spread_eur(1_000, kind)


def test_paper_fill_spread_matches_the_shared_rule(monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.foundation.core.db import Base

    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine, autoflush=False, autocommit=False)()
    for kind in ("etf", "stock", "money_market"):
        monkeypatch.setattr(paper_portfolio, "resolve_paper_asset_type", lambda *_a, _k=kind, **_k2: _k)
        assert fill_spread_bps(db, "X") == costs.half_spread_bps(kind)
