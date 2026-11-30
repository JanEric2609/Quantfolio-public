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
