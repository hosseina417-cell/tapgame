import statistics

import pytest

from scanner import config, indicators
from helpers import wave


def test_sma_and_ema():
    assert indicators.sma([1, 2, 3, 4], 2) == [None, 1.5, 2.5, 3.5]
    # seed = SMA(1,2,3)=2 ؛ alpha=0.5
    assert indicators.ema([1, 2, 3, 4, 5], 3) == [None, None, 2.0, 3.0, 4.0]
    assert indicators.ema([None, 1, 2, 3], 3) == [None, None, None, 2.0]


def test_rsi_extremes_and_known_value():
    assert indicators.rsi(list(range(1, 30)))[-1] == 100.0
    assert indicators.rsi(list(range(30, 1, -1)))[-1] == 0.0
    assert indicators.rsi([5.0] * 30)[-1] == 50.0
    # نمونه کلاسیک Wilder
    closes = [44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10, 45.42, 45.84, 46.08, 45.89,
              46.03, 45.61, 46.28, 46.28]
    assert indicators.rsi(closes, 14)[-1] == pytest.approx(70.46, abs=0.01)


def test_bollinger_uses_population_std():
    data = [2, 4, 4, 4, 5, 5, 7, 9]
    mid, up, low = indicators.bollinger(data, 8, 2)
    assert mid[-1] == 5 and up[-1] == pytest.approx(9) and low[-1] == pytest.approx(1)
    assert statistics.pstdev(data) == 2


def test_atr_constant_range():
    n = 30
    assert indicators.atr([11] * n, [9] * n, [10] * n, 14)[-1] == pytest.approx(2)


def test_indicators_are_causal():
    params = config.build()["indicators"]
    data = wave(400)
    full = indicators.compute(data, params)
    part = indicators.compute(data[:300], params)
    for key, series in part.items():
        assert series == full[key][:300], key
