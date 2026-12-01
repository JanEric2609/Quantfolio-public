from decimal import Decimal

from app.decision.llm_portfolio.gates import check_sell_gates


def _gate(qty: str, price: str):
    return check_sell_gates(
        ticker="SAP.DE", quantity=Decimal(qty), price=Decimal(price),
        book={"SAP.DE": (3000.0, "stock"), "EUNL.DE": (30000.0, "etf")}, cash=0.0,
        mandate_config={"min_etf_pct": 0.0}, cumulative_totals={},
    )


def test_sub_ticket_sell_is_refused():
    gate = _gate("0.0779", "190")  # about 15 EUR against a 33k book (ticket 330)
    assert gate["passed"] is False
    assert any(c["name"] == "MIN_TICKET" and not c["passed"] for c in gate["checks"])


def test_sell_above_ticket_passes():
    gate = _gate("2", "190")  # 380 EUR
    assert gate["passed"] is True
    assert all(c["passed"] for c in gate["checks"])


def test_full_exit_of_two_percent_name_books_the_rate_capped_third():
    # 700 EUR is about 2 % of a 33k book: above the 330 ticket as intended, only a third (233) after the rate cap
    gate = check_sell_gates(
        ticker="SAP.DE", quantity=Decimal("3.68"), price=Decimal("190"),
        book={"SAP.DE": (700.0, "stock"), "EUNL.DE": (32300.0, "etf")}, cash=0.0,
        mandate_config={"min_etf_pct": 0.0}, cumulative_totals={},
    )
    assert gate["passed"] is True
    assert gate["quantity"] < Decimal("3.68")
