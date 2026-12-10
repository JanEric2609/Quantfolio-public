"""F2 (roadmap 2026-12-09): the plan shows the sale a full rebalance would make and contribution-first avoids."""
from __future__ import annotations

from app.decision.monthly_plan import avoided_sales


def test_overweight_line_that_new_money_fixes_counts_as_an_avoided_sale():
    # 6,000 of a 10,000 book is core against a 50 % target; 1,000 comes in, so the full rebalance sells 500.
    assert avoided_sales(6000.0, 50.0, 11000.0, 0.0, True) == 500.0


def test_a_sale_the_plan_does_make_is_not_counted_as_avoided():
    assert avoided_sales(6000.0, 50.0, 11000.0, 500.0, True) == 0.0
    assert avoided_sales(6000.0, 50.0, 11000.0, 200.0, True) == 300.0


def test_locked_zero_target_and_underweight_lines_have_nothing_avoided():
    assert avoided_sales(6000.0, 50.0, 11000.0, 0.0, False) == 0.0
    assert avoided_sales(500.0, 0.0, 11000.0, 0.0, True) == 0.0
    assert avoided_sales(4000.0, 50.0, 11000.0, 0.0, True) == 0.0
    assert avoided_sales(5500.4, 50.0, 11000.0, 0.0, True) == 0.0  # under EUR 1 is noise
