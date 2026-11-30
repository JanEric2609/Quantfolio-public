import numpy as np

from app.foundation.allocation import _cap_weights
from app.foundation.quant_metrics import holm_bonferroni


def test_holm_treats_nan_and_none_as_no_evidence():
    adj = holm_bonferroni([float("nan"), None, 0.01])
    assert adj[0] == 1.0 and adj[1] == 1.0
    assert abs(adj[2] - 0.03) < 1e-12


def test_cap_weights_with_all_zero_free_lines_is_finite():
    w = _cap_weights(np.array([1.0, 0.0, 0.0]), 0.5)
    assert np.isfinite(w).all()
    assert abs(w.sum() - 1.0) < 1e-9


def _db():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.foundation.core.db import Base

    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


def test_manual_sale_of_an_unclassified_lot_gets_no_fund_credit():
    from datetime import date
    from decimal import Decimal

    from app.foundation import tax_cockpit
    from app.foundation.models.entities import TaxLot, User

    db = _db()
    user = User(username="owner", password_hash="x")
    db.add(user)
    db.commit()
    db.add(TaxLot(
        user_id=user.id, isin="US0000000001", symbol="XYZ", fund_class="other", teilfreistellung_pct=Decimal("0"),
        acquired_at=date(2023, 1, 2), quantity_initial=Decimal("10"), quantity_remaining=Decimal("10"),
        cost_basis_eur=Decimal("1000"), source="manual",
    ))
    db.commit()
    event = tax_cockpit.record_sale_via_fifo(
        db, user.id, isin="US0000000001", sell_date=date(2025, 6, 2),
        sell_quantity=Decimal("10"), sell_price_per_unit_eur=Decimal("80"),
    )
    assert event.bucket == "sonstige"  # no share evidence: the general pot
    assert Decimal(str(event.realised_gain_eur)) == Decimal("-200")


def test_seeding_converts_a_usd_buy_to_eur(monkeypatch):
    from datetime import UTC, datetime
    from decimal import Decimal

    from app.foundation import ecb_fx, tax_cockpit
    from app.foundation.models.entities import ActivityLedgerEntry, TaxLot, User

    monkeypatch.setattr(ecb_fx, "eur_per_unit", lambda db, ccy, on: (0.9, "ecb"))
    db = _db()
    user = User(username="owner", password_hash="x")
    db.add(user)
    db.commit()
    db.add(ActivityLedgerEntry(
        user_id=user.id, activity_type="buy", isin="US0000000001", symbol="XYZ", quantity=Decimal("10"),
        dedupe_hash="h1", description="buy", price=Decimal("100"), fees=Decimal("1"), currency="USD", amount=Decimal("-1001"),
        date=datetime(2024, 3, 4, tzinfo=UTC),
    ))
    db.commit()
    assert tax_cockpit.seed_lots_from_activity(db, user.id) == 1
    lot = db.query(TaxLot).one()
    assert Decimal(str(lot.cost_basis_eur)) == Decimal("900.9")
