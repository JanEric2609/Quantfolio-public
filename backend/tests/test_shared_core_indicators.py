"""One RSI / Bollinger / EMA: the vectorised and replay copies must equal foundation/technical.py."""
import math
import random

import pandas as pd

from app.foundation import technical


def _closes(seed=3, n=120):
    random.seed(seed)
    out, p = [], 100.0
    for _ in range(n):
        p *= 1 + random.gauss(0.0003, 0.012)
        out.append(p)
    return out


def test_rsi_series_equals_scalar_rsi_at_every_bar():
    closes = _closes()
    for n in (2, 14):
        s = technical.rsi_series(closes, n)
        for i in range(len(closes)):
            ref = technical.rsi(closes[: i + 1], n)
            if ref is None:
                assert math.isnan(s.iloc[i])
            else:
                assert abs(s.iloc[i] - ref) < 1e-9


def test_bollinger_series_equals_scalar_bollinger():
    closes = _closes()
    lo, mid, up = technical.bollinger_series(closes, 20, 2.0)
    for i in range(19, len(closes)):
        ref = technical.bollinger(closes[: i + 1], 20, 2.0)
        assert ref is not None
        assert abs(lo.iloc[i] - ref[0]) < 1e-9 and abs(mid.iloc[i] - ref[1]) < 1e-9 and abs(up.iloc[i] - ref[2]) < 1e-9


def test_trend_cell_ema_exit_uses_technical_ema():
    from app.lab.algo_lab.trend_cell import ema_exit

    closes = _closes(7, 80)
    ema = technical.ema_series(closes, 50)[-1]
    assert ema_exit(closes, "long") == (closes[-1] < ema)
    assert ema_exit(closes, "short") == (closes[-1] > ema)


def test_flat_series_rsi_is_neutral():
    s = technical.rsi_series(pd.Series([10.0] * 10), 2)
    assert s.iloc[-1] == 50.0
