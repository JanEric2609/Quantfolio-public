"""One implementation per metric: the engine's metrics module is the canonical one, not a copy."""
from app.decision.engine import metrics as engine_metrics
from app.foundation import quant_metrics as canonical

_NAMES = [
    "alpha", "annualised_return", "annualised_volatility", "beta", "calmar_ratio", "downside_deviation",
    "kurtosis", "max_drawdown", "r_squared", "sharpe_ratio", "sharpe_standard_error", "skewness",
    "sortino_ratio", "treynor_ratio",
]


def test_engine_metrics_are_the_canonical_functions():
    for name in _NAMES:
        assert getattr(engine_metrics, name) is getattr(canonical, name), name


def test_flat_equity_curve_is_not_underwater():
    out = engine_metrics.max_drawdown([0.0] * 20)
    assert out == {"max_drawdown": 0.0, "max_drawdown_duration": 0.0}


def test_golden_drawdown_and_ratios():
    r = [0.02, -0.05, 0.0, 0.0, 0.03, -0.01]
    dd = engine_metrics.max_drawdown(r)
    assert abs(dd["max_drawdown"] - (-0.05)) < 1e-12
    assert dd["max_drawdown_duration"] == 5.0
    assert engine_metrics.annualised_return([0.01, -1.0]) == -1.0
