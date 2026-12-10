import numpy as np
import pytest

from ml.indicators.ta import adx, atr, ema, rsi_wilder


def test_rsi_matches_app_wilder_seed():
    closes = np.array([10, 10, 10, 10, 12, 11, 9, 8], dtype=float)
    values = rsi_wilder(closes, 3)
    assert np.isnan(values[:4]).all()
    assert values[4] == 100.0
    assert values[5] == pytest.approx(100.0 - 300.0 / 7.0)
    assert values[6] == 25.0
    assert values[7] == pytest.approx(1600.0 / 91.0)


def test_ema_of_constant_series_is_constant():
    values = ema(np.full(12, 5.0), 3)
    assert np.isnan(values[0])
    assert values[2] == 5.0
    assert values[-1] == 5.0


def test_atr_of_unit_range_is_one():
    close = np.full(30, 50.0)
    high = close + 0.6
    low = close - 0.4
    values = atr(high, low, close, period=3)
    assert values[3] == pytest.approx(1.0)
    assert values[-1] == pytest.approx(1.0)


def test_adx_on_uptrend_is_finite_and_elevated():
    close = np.linspace(100, 180, 80)
    high = close + 0.5
    low = close - 0.4
    values = adx(high, low, close, period=14)
    assert np.isfinite(values[-1])
    assert 0.0 <= values[-1] <= 100.0
    assert values[-1] > 20.0
