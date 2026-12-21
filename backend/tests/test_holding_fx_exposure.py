"""FX exposure follows the currency a holding is priced in, not the one it was booked in: DKB books a Nasdaq share
bought at Tradegate in EUR, which used to exempt it from every FX scenario (ADR 0007 amendment 3)."""
from decimal import Decimal
from uuid import uuid4

import pytest
from conftest import _memory_db

from app.foundation.etf_currency import exposure_for_holding
from app.foundation.models.entities import Holding


def _holding(ticker: str) -> Holding:
    return Holding(
        id=uuid4().hex, portfolio_id="p", ticker=ticker, name=ticker, asset_type="stock",
        quantity=Decimal("1"), avg_buy_price=Decimal("100"), currency="EUR",
    )


def test_a_dollar_share_booked_in_euros_is_foreign():
    db = _memory_db()
    assert exposure_for_holding(db, _holding("AAPL")).foreign_share("EUR") == pytest.approx(1.0)
    assert exposure_for_holding(db, _holding("SAP.DE")).foreign_share("EUR") == pytest.approx(0.0)
