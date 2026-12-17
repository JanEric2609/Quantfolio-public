"""Simulate the critical value behind ``ladder.SN_CS_Q95`` (self-normalised confidence sequence, forward normaliser).

Kutta and Shao (arXiv 2611.26536), eqs. (13), (14), (16): the 95 % quantile of
``sup_{1<=x<=X_MAX} |W(x)| / (sqrt(x) * rho(x) * V_fw(x))`` with ``rho(x) = log(e + log x)`` and
``V_fw(x) = (1/x) * sqrt(integral_0^x (W(u) - (u/x) W(x))^2 du)``, on Brownian paths.

Usage: ``python scripts/sn_cs_critical_value.py`` (about a minute). Prints the 80, 90 and 95 % quantiles.
"""
from __future__ import annotations

import numpy as np

X_MAX = 30
STEPS_PER_UNIT = 40
PATHS_PER_BATCH = 1500
BATCHES = 8


def main(seed: int = 20261217) -> None:
    rng = np.random.default_rng(seed)
    dt = 1.0 / STEPS_PER_UNIT
    n = X_MAX * STEPS_PER_UNIT
    u = np.arange(1, n + 1) * dt
    keep = u >= 1.0
    rho = np.log(np.e + np.log(u[keep]))
    i2 = np.cumsum(u**2) * dt
    stats: list[np.ndarray] = []
    for _ in range(BATCHES):
        w = np.cumsum(rng.normal(0.0, np.sqrt(dt), (PATHS_PER_BATCH, n)), axis=1)
        i0 = np.cumsum(w**2, axis=1) * dt
        i1 = np.cumsum(w * u, axis=1) * dt
        v = np.sqrt(np.maximum((i0 - 2 * w / u * i1 + w**2 / u**2 * i2) / u**2, 1e-300))
        stats.append((np.abs(w[:, keep]) / (np.sqrt(u[keep]) * rho * v[:, keep])).max(axis=1))
    sup = np.concatenate(stats)
    for level in (0.80, 0.90, 0.95):
        print(f"{level:.2f}: {np.quantile(sup, level):.2f}")


if __name__ == "__main__":
    main()
