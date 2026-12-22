"""L-E13: coverage and hit rates on dependent data get block-based standard errors."""
import math

from app.foundation import forecast_verification as fv
from app.foundation.tail_risk import var_backtest


def test_block_se_grows_when_hits_cluster():
    spread = [i % 10 == 0 for i in range(400)]
    clustered = [(i // 40) % 10 == 0 for i in range(400)]  # same share, in one long run per 400
    blocks = [i // 20 for i in range(400)]
    assert sum(spread) == sum(clustered)
    assert fv.block_se(clustered, blocks) > 3 * (fv.block_se(spread, blocks) or 0.0) + 0.01
    assert fv.block_se([True, False], [0, 0]) is None and fv.block_se([], []) is None


def test_coverage_interval_only_ever_widens():
    inside = [not (i // 25) % 5 == 0 for i in range(300)]
    iid = fv.coverage(inside, 0.8)
    dep = fv.coverage(inside, 0.8, blocks=[i // 50 for i in range(300)])
    assert dep.ci_low <= iid.ci_low and dep.ci_high >= iid.ci_high
    assert dep.ci_high - dep.ci_low > iid.ci_high - iid.ci_low
    assert fv.widen_for_blocks(None, inside, [0] * 300) is None


def test_var_backtest_adds_a_block_p_value_for_clustered_breaches():
    calm = [0.001 * math.sin(i) for i in range(1500)]
    for i in range(700, 730):  # one bad month
        calm[i] = -0.05
    bt = var_backtest(calm)
    assert bt is not None and bt["standard_error"] > 0
    assert bt["p_value_block"] >= bt["p_value"]
