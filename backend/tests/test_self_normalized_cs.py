import numpy as np

from app.decision.graduation import ladder


def test_too_short_history_has_no_sequence():
    assert ladder.self_normalized_cs(np.zeros(ladder.SN_CS_BURN_IN - 1)) is None


def test_no_excess_rarely_excludes_zero_even_with_autocorrelation():
    rng = np.random.default_rng(7)
    false = 0
    trials = 150
    for _ in range(trials):
        e = rng.normal(0, 0.01, 600)
        x = np.empty_like(e)  # AR(1), phi 0.4: serial dependence the betting e-process assumes away
        x[0] = e[0]
        for t in range(1, len(e)):
            x[t] = 0.4 * x[t - 1] + e[t]
        # Check at every day from the burn-in on: a confidence sequence holds over all of them at once.
        hit = any(ladder.self_normalized_cs(x[:n])["excludes_zero"] for n in range(ladder.SN_CS_BURN_IN, 601, 40))
        false += hit
    assert false / trials < 0.12


def test_a_large_steady_edge_is_found_and_the_band_is_annualised():
    rng = np.random.default_rng(3)
    x = rng.normal(0.003, 0.005, 400)
    out = ladder.self_normalized_cs(x)
    assert out is not None and out["excludes_zero"] is True and out["level"] == 0.95
    assert out["alpha_low"] < x.mean() * ladder.TRADING_DAYS_PER_YEAR < out["alpha_high"]
    assert out["beyond_calibrated_horizon"] is False
