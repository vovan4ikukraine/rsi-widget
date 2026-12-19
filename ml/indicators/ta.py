"""Causal indicators.

RSI matches the app: the seed average covers the first `period` changes and the
first published value is one Wilder step later (index `period + 1`).
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def rsi_wilder(closes: np.ndarray, period: int) -> np.ndarray:
    values = np.asarray(closes, dtype=float)
    out = np.full(values.shape[0], np.nan)
    if period < 1 or values.shape[0] < period + 2:
        return out

    gain = 0.0
    loss = 0.0
    for i in range(1, period + 1):
        change = values[i] - values[i - 1]
        if change > 0:
            gain += change
        else:
            loss -= change
    au = gain / period
    ad = loss / period

    for i in range(period + 1, values.shape[0]):
        change = values[i] - values[i - 1]
        up = change if change > 0 else 0.0
        down = -change if change < 0 else 0.0
        au = (au * (period - 1) + up) / period
        ad = (ad * (period - 1) + down) / period
        if ad == 0:
            rsi = 100.0
        else:
            rs = au / ad
            rsi = 100.0 - (100.0 / (1.0 + rs))
        out[i] = min(100.0, max(0.0, rsi))
    return out


def ema(values: np.ndarray, period: int) -> np.ndarray:
    series = np.asarray(values, dtype=float)
    out = np.full(series.shape[0], np.nan)
    if period < 1 or series.shape[0] < period:
        return out
    alpha = 2.0 / (period + 1.0)
    prev = float(np.mean(series[:period]))
    out[period - 1] = prev
    for i in range(period, series.shape[0]):
        prev = alpha * series[i] + (1.0 - alpha) * prev
        out[i] = prev
    return out


def atr(high: np.ndarray, low: np.ndarray, close: np.ndarray, period: int = 14) -> np.ndarray:
    high = np.asarray(high, dtype=float)
    low = np.asarray(low, dtype=float)
    close = np.asarray(close, dtype=float)
    n = close.shape[0]
    out = np.full(n, np.nan)
    if period < 1 or n < period + 1:
        return out

    tr = np.empty(n)
    tr[0] = high[0] - low[0]
    for i in range(1, n):
        tr[i] = max(
            high[i] - low[i],
            abs(high[i] - close[i - 1]),
            abs(low[i] - close[i - 1]),
        )
    prev = float(np.mean(tr[1 : period + 1]))
    out[period] = prev
    for i in range(period + 1, n):
        prev = (prev * (period - 1) + tr[i]) / period
        out[i] = prev
    return out


def adx(high: np.ndarray, low: np.ndarray, close: np.ndarray, period: int = 14) -> np.ndarray:
    high = np.asarray(high, dtype=float)
    low = np.asarray(low, dtype=float)
    close = np.asarray(close, dtype=float)
    n = close.shape[0]
    out = np.full(n, np.nan)
    if period < 1 or n <= period * 2:
        return out

    up_move = high[1:] - high[:-1]
    down_move = low[:-1] - low[1:]
    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)
    tr = np.maximum(
        high[1:] - low[1:],
        np.maximum(np.abs(high[1:] - close[:-1]), np.abs(low[1:] - close[:-1])),
    )

    def wilder_sum(values: np.ndarray) -> np.ndarray:
        smoothed = np.full(n, np.nan)
        seed = float(np.sum(values[:period]))
        smoothed[period] = seed
        prev = seed
        for i in range(period, values.shape[0]):
            prev = prev - (prev / period) + values[i]
            smoothed[i + 1] = prev
        return smoothed

    atr_s = wilder_sum(tr)
    plus_s = wilder_sum(plus_dm)
    minus_s = wilder_sum(minus_dm)
    dx = np.full(n, np.nan)
    for i in range(period, n):
        if not np.isfinite(atr_s[i]) or atr_s[i] == 0:
            continue
        plus_di = 100.0 * plus_s[i] / atr_s[i]
        minus_di = 100.0 * minus_s[i] / atr_s[i]
        denom = plus_di + minus_di
        dx[i] = 0.0 if denom == 0 else 100.0 * abs(plus_di - minus_di) / denom

    seed_dx = dx[period : period * 2]
    if seed_dx.shape[0] < period or not np.all(np.isfinite(seed_dx)):
        return out
    prev_adx = float(np.mean(seed_dx))
    first = period * 2 - 1
    out[first] = prev_adx
    for i in range(first + 1, n):
        if not np.isfinite(dx[i]):
            out[i] = prev_adx
            continue
        prev_adx = (prev_adx * (period - 1) + dx[i]) / period
        out[i] = prev_adx
    return out


def bb_width(close: np.ndarray, period: int = 20, k: float = 2.0) -> np.ndarray:
    _upper, mid, _lower = bollinger_bands(close, period, k)
    width = (2.0 * k * pd.Series(np.asarray(close, dtype=float)).rolling(period).std(ddof=0)) / pd.Series(mid)
    return width.replace([np.inf, -np.inf], np.nan).to_numpy()


def bollinger_bands(
    close: np.ndarray, period: int = 20, k: float = 2.0
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    series = pd.Series(np.asarray(close, dtype=float))
    mid = series.rolling(period).mean()
    std = series.rolling(period).std(ddof=0)
    upper = mid + k * std
    lower = mid - k * std
    return (
        upper.replace([np.inf, -np.inf], np.nan).to_numpy(),
        mid.replace([np.inf, -np.inf], np.nan).to_numpy(),
        lower.replace([np.inf, -np.inf], np.nan).to_numpy(),
    )


def macd(
    close: np.ndarray, fast: int = 12, slow: int = 26, signal_period: int = 9
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    line = ema(close, fast) - ema(close, slow)
    signal = np.full(line.shape[0], np.nan)
    finite = np.isfinite(line)
    if int(finite.sum()) >= signal_period:
        start = int(np.argmax(finite))
        signal[start:] = ema(line[start:], signal_period)
    hist = line - signal
    return line, signal, hist


def stochastic(
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    k_period: int = 14,
    d_period: int = 3,
) -> tuple[np.ndarray, np.ndarray]:
    high = np.asarray(high, dtype=float)
    low = np.asarray(low, dtype=float)
    close = np.asarray(close, dtype=float)
    k_line = np.full(close.shape[0], np.nan)
    for i in range(k_period - 1, close.shape[0]):
        lowest = float(np.min(low[i - k_period + 1 : i + 1]))
        highest = float(np.max(high[i - k_period + 1 : i + 1]))
        if highest == lowest:
            k_line[i] = 50.0
        else:
            k_line[i] = 100.0 * (close[i] - lowest) / (highest - lowest)
    d_line = pd.Series(k_line).rolling(d_period).mean().to_numpy()
    return k_line, d_line
