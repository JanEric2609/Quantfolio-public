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
    # The fallback is the stock rate; only a known ETF gets the tighter one.
    assert tax_cockpit.HARVEST_SPREAD_BPS == Decimal("10.0")
    assert tax_cockpit.HARVEST_ETF_SPREAD_BPS == Decimal("5.0")
    assert tax_cockpit._harvest_spread_bps("IE00B4L5Y983", {"IE00B4L5Y983": {}}) == Decimal("5.0")
    assert tax_cockpit._harvest_spread_bps("DE0007164600", {"IE00B4L5Y983": {}}) == Decimal("10.0")
    assert tax_cockpit._harvest_spread_bps("DE0007164600", None) == Decimal("10.0")


def test_near_break_even_stock_keeps_the_stock_spread_in_the_harvest():
    from datetime import date

    from app.foundation.tax_calc.jurisdictions.de.gain_harvest import Holding, OpenLot, plan_gain_harvest

    def holding(spread):
        return Holding(
            isin="DE0007164600", name="Stock", price_eur=Decimal("1700"),
            teilfreistellung_pct=Decimal("0"),
            lots=(OpenLot(date(2020, 1, 1), Decimal("1"), Decimal("1615")),),
            order_fee_eur=Decimal("10"), spread_bps=spread,
        )

    room = Decimal("1000")
    at_stock = plan_gain_harvest([holding(Decimal("10"))], room, lambda n: Decimal("10"), Decimal("5"))
    at_etf = plan_gain_harvest([holding(Decimal("5"))], room, lambda n: Decimal("10"), Decimal("5"))
    default = plan_gain_harvest([holding(None)], room, lambda n: Decimal("10"), Decimal("5"))
    assert at_stock == []  # net -0.98 at 10 bp: skipped
    assert len(at_etf) == 1 and len(default) == 1


def test_lab_backtests_share_one_default_cost():
    from app.foundation.broker_fees import BACKTEST_COMMISSION_BPS, BACKTEST_SLIPPAGE_BPS
    from app.lab.backtest_vbt.engine import BacktestSpec
    from app.lab.quant_lab.costs import CostModel

    from dataclasses import fields

    from app.interface.api.quant.backtest import BacktestRunRequest

    model = CostModel()
    spec = {f.name: f.default for f in fields(BacktestSpec)}
    assert spec["commission"] == BACKTEST_COMMISSION_BPS / 10_000.0
    assert spec["slippage"] == BACKTEST_SLIPPAGE_BPS / 10_000.0
    request = BacktestRunRequest(ticker="X")
    assert (request.commission_bps, request.spread_bps) == (BACKTEST_COMMISSION_BPS, BACKTEST_SLIPPAGE_BPS)
    assert (model.commission_bps, model.spread_bps) == (BACKTEST_COMMISSION_BPS, BACKTEST_SLIPPAGE_BPS)
    # Same numbers the vectorbt harness used as literals before: 0.1 % and 0.05 %.
    assert (BACKTEST_COMMISSION_BPS, BACKTEST_SLIPPAGE_BPS) == (10.0, 5.0)
    assert BACKTEST_COMMISSION_BPS / 10_000.0 == 0.001 and BACKTEST_SLIPPAGE_BPS / 10_000.0 == 0.0005
