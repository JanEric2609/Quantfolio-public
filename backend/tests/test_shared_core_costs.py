"""One price list: the tax cockpit's harvest fee equals the shared broker fee function."""
from decimal import Decimal

from app.foundation import tax_cockpit
from app.foundation.broker_fees import dkb_order_fee


def test_harvest_fee_is_the_dkb_price_list_at_every_tier_edge():
    for amount in ("1", "4999.99", "5000", "5000.01", "19999", "20000", "20000.01", "250000"):
        assert tax_cockpit._harvest_order_fee(Decimal(amount)) == Decimal(str(dkb_order_fee(float(amount))))


def test_harvest_fee_values_unchanged():
    # Before this slice: 10 up to 5,000, 15 up to 20,000, 30 above (the restated tiers).
    assert tax_cockpit._harvest_order_fee(Decimal("5000")) == Decimal("10")
    assert tax_cockpit._harvest_order_fee(Decimal("20000")) == Decimal("15")
    assert tax_cockpit._harvest_order_fee(Decimal("20001")) == Decimal("30")


def test_flat_fee_table_uses_the_shared_constant():
    from app.foundation.broker_fees import SCALABLE_ORDER_FEE_EUR

    assert tax_cockpit._FLAT_ORDER_FEE_EUR["scalable"] == Decimal(str(SCALABLE_ORDER_FEE_EUR))


def test_one_half_spread_table():
    from app.decision import trade_check
    from app.foundation.broker_fees import HALF_SPREAD_BPS
    from app.lab.satellite import spec

    assert HALF_SPREAD_BPS == {"etf": 5.0, "stock": 10.0}
    assert trade_check.HALF_SPREAD_BPS is HALF_SPREAD_BPS
    assert spec.SPREAD_BPS == HALF_SPREAD_BPS["stock"]
    assert tax_cockpit.HARVEST_SPREAD_BPS == Decimal("5.0")
