"""Swing points that are knowable at the signal close."""

from __future__ import annotations

import numpy as np


def _window(values: np.ndarray, t: int, lookback: int) -> tuple[int, int] | None:
    if t <= 0 or t > len(values):
        return None
    start = t - lookback
    if start < 0:
        return None
    return start, t


def _pivot_low(values: np.ndarray, i: int, left: int, right: int) -> bool:
    price = values[i]
    for k in range(1, left + 1):
        if not price < values[i - k]:
            return False
    for k in range(1, right + 1):
        if not price < values[i + k]:
            return False
    return True


def _pivot_high(values: np.ndarray, i: int, left: int, right: int) -> bool:
    price = values[i]
    for k in range(1, left + 1):
        if not price > values[i - k]:
            return False
    for k in range(1, right + 1):
        if not price > values[i + k]:
            return False
    return True


def swing_low(
    low: np.ndarray,
    t: int,
    lookback: int,
    left: int = 2,
    right: int = 2,
) -> float | None:
    """Lowest confirmed fractal in the `lookback` bars before `t`, else the window minimum."""
    bounds = _window(np.asarray(low, dtype=float), t, lookback)
    if bounds is None:
        return None
    start, end = bounds
    values = np.asarray(low, dtype=float)
    best_price = None
    best_i = None
    for i in range(start + left, end - right):
        if not _pivot_low(values, i, left, right):
            continue
        price = float(values[i])
        if best_price is None or price < best_price or (price == best_price and i > best_i):
            best_price = price
            best_i = i
    if best_price is None:
        return float(np.min(values[start:end]))
    return best_price


def lowest_low(low: np.ndarray, t: int, lookback: int) -> float | None:
    """Lowest low of the `lookback` closed bars ending at the signal candle.

    A confirmed fractal from before a sharp drop often sits above the market.
    The stop has to go under the low that is already printed, including this candle.
    """
    values = np.asarray(low, dtype=float)
    if t < 0 or t >= len(values):
        return None
    start = t - lookback + 1
    if start < 0:
        return None
    return float(np.min(values[start : t + 1]))


def swing_high(
    high: np.ndarray,
    t: int,
    lookback: int,
    left: int = 2,
    right: int = 2,
) -> float | None:
    bounds = _window(np.asarray(high, dtype=float), t, lookback)
    if bounds is None:
        return None
    start, end = bounds
    values = np.asarray(high, dtype=float)
    best_price = None
    best_i = None
    for i in range(start + left, end - right):
        if not _pivot_high(values, i, left, right):
            continue
        price = float(values[i])
        if best_price is None or price > best_price or (price == best_price and i > best_i):
            best_price = price
            best_i = i
    if best_price is None:
        return float(np.max(values[start:end]))
    return best_price
