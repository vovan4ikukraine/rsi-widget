"""Display indicators for the pattern lab. Values at bar t use only bars up to t."""

from __future__ import annotations

import numpy as np
import pandas as pd

from ml.indicators.ta import atr, bollinger_bands, ema, macd, rsi_wilder, stochastic


def add_chart_columns(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.copy()
    close = out["close"].to_numpy(dtype=float)
    high = out["high"].to_numpy(dtype=float)
    low = out["low"].to_numpy(dtype=float)
    out["rsi_6"] = rsi_wilder(close, 6)
    out["rsi_7"] = rsi_wilder(close, 7)
    out["rsi_14"] = rsi_wilder(close, 14)
    for period in (20, 50, 100, 200):
        out[f"ema_{period}"] = ema(close, period)
    out["atr_14"] = atr(high, low, close, 14)
    upper, mid, lower = bollinger_bands(close, 20, 2.0)
    out["bb_upper"] = upper
    out["bb_mid"] = mid
    out["bb_lower"] = lower
    line, signal, hist = macd(close)
    out["macd"] = line
    out["macd_signal"] = signal
    out["macd_hist"] = hist
    k_line, d_line = stochastic(high, low, close, 14, 3)
    out["stoch_k"] = k_line
    out["stoch_d"] = d_line
    return out
