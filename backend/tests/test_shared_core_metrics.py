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


def test_one_trading_days_constant():
    from app.decision.advisor import promotion
    from app.decision.verification import daily_tests, trust
    from app.foundation import capital_ladder
    from app.lab.calibration import harness
    from app.lab.quant_lab import strategy_backtest

    for mod, name in [(promotion, "TRADING_DAYS_PER_YEAR"), (daily_tests, "TRADING_DAYS_PER_YEAR"),
                      (trust, "TRADING_DAYS_PER_YEAR"), (capital_ladder, "TRADING_DAYS_PER_YEAR"),
                      (harness, "TRADING_DAYS_PER_YEAR"), (strategy_backtest, "TRADING_DAYS")]:
        assert getattr(mod, name) == canonical.TRADING_DAYS_PER_YEAR


def test_drawdown_helpers_share_one_sign_and_agree():
    from app.decision.advisor.promotion import max_drawdown as promo_dd
    from app.lab.options_lab.protective_put import _drawdown
    from app.lab.ranking_replay.panels import max_drawdown as panel_dd
    import numpy as np

    rets = [0.02, -0.05, 0.0, 0.0, 0.03, -0.01]
    wealth = [1.0]
    for r in rets:
        wealth.append(wealth[-1] * (1 + r))
    canon = canonical.drawdown_from_values(wealth)
    assert canon is not None and canon < 0
    assert abs(canon - canonical.max_drawdown(rets)["max_drawdown"]) < 1e-12
    assert abs(promo_dd(wealth) + canon) < 1e-12          # positive depth view
    assert abs(panel_dd(np.array(rets)) + canon) < 1e-12  # positive depth view
    assert abs(_drawdown(np.array(wealth)) - canon) < 1e-12
    assert canonical.drawdown_from_values([1.0]) is None
    assert canonical.drawdown_from_values([1.0, 1.1, 1.2]) == 0.0


def test_current_drawdown():
    assert abs(canonical.current_drawdown([0.1, -0.1]) + 0.1) < 1e-12
    assert canonical.current_drawdown([0.1, 0.1]) == 0.0


def test_a_wipeout_is_a_full_drawdown():
    from app.lab.ranking_replay.panels import max_drawdown as panel_dd
    import numpy as np

    assert canonical.drawdown_from_values([10000, 10500, 0, 9800]) == -1.0
    assert canonical.drawdown_from_values([100.0, 0.0]) == -1.0
    assert panel_dd(np.array([0.05, -1.0, 0.1])) == 1.0
