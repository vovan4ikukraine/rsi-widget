"""Triple-barrier labels. Future bars are read only inside this module."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from ml import config


@dataclass(frozen=True)
class PathResult:
    outcome_1_5: str
    outcome_2_0: str
    y_1_5: float | None
    y_2_0: float | None
    reached_2r: float | None
    mfe_r: float | None
    mae_r: float | None
    bars_to_outcome: int | None
    horizon_close: float | None


def stop_from_swing(swing_low: float, atr_value: float, buffer: float | None = None) -> float:
    buffer = config.ATR_BUFFER if buffer is None else buffer
    return float(swing_low) - float(buffer) * float(atr_value)


def _y(outcome: str) -> float | None:
    if outcome == "win":
        return 1.0
    if outcome == "loss":
        return 0.0
    return None


def _blank(status: str) -> PathResult:
    return PathResult(
        outcome_1_5=status,
        outcome_2_0=status,
        y_1_5=None,
        y_2_0=None,
        reached_2r=None,
        mfe_r=None,
        mae_r=None,
        bars_to_outcome=None,
        horizon_close=None,
    )


def label_path(
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    entry_index: int,
    entry_price: float,
    sl_price: float,
    horizon: int | None = None,
    target_primary: float | None = None,
    target_secondary: float | None = None,
) -> PathResult:
    """Label the race between the stop and 1.5R / 2R.

    The window is `horizon` candles starting at the entry candle.
    A candle that trades through both the stop and a target counts as a stop.
    """
    horizon = config.HORIZON if horizon is None else horizon
    target_primary = config.TARGET_PRIMARY if target_primary is None else target_primary
    target_secondary = config.TARGET_SECONDARY if target_secondary is None else target_secondary

    high = np.asarray(high, dtype=float)
    low = np.asarray(low, dtype=float)
    close = np.asarray(close, dtype=float)
    n = close.shape[0]

    if entry_index < 0 or entry_index >= n or entry_index + horizon > n:
        return _blank("open")
    if not math.isfinite(entry_price) or not math.isfinite(sl_price):
        return _blank("invalid")

    horizon_close = float(close[entry_index + horizon - 1])
    risk = float(entry_price) - float(sl_price)
    if risk <= 0:
        # The next open is already through the stop, so the planned loss is taken.
        return PathResult(
            outcome_1_5="loss",
            outcome_2_0="loss",
            y_1_5=0.0,
            y_2_0=0.0,
            reached_2r=0.0,
            mfe_r=0.0,
            mae_r=1.0,
            bars_to_outcome=1,
            horizon_close=horizon_close,
        )

    tp_primary = float(entry_price) + target_primary * risk
    tp_secondary = float(entry_price) + target_secondary * risk
    primary = None
    secondary = None
    bars = None
    max_high = float(entry_price)
    min_low = float(entry_price)

    for offset in range(horizon):
        i = entry_index + offset
        bar_high = float(high[i])
        bar_low = float(low[i])
        hit_sl = bar_low <= sl_price
        hit_primary = bar_high >= tp_primary
        hit_secondary = bar_high >= tp_secondary
        if primary is None:
            max_high = max(max_high, bar_high)
            min_low = min(min_low, bar_low)
            if hit_sl:
                primary = "loss"
                bars = offset + 1
            elif hit_primary:
                primary = "win"
                bars = offset + 1
        if secondary is None:
            if hit_sl:
                secondary = "loss"
            elif hit_secondary:
                secondary = "win"
        if primary is not None and secondary is not None:
            break

    if primary is None:
        primary = "timeout"
        bars = horizon
    if secondary is None:
        secondary = "timeout"

    return PathResult(
        outcome_1_5=primary,
        outcome_2_0=secondary,
        y_1_5=_y(primary),
        y_2_0=_y(secondary),
        reached_2r=1.0 if secondary == "win" else 0.0,
        mfe_r=max(0.0, (max_high - float(entry_price)) / risk),
        mae_r=max(0.0, (float(entry_price) - min_low) / risk),
        bars_to_outcome=bars,
        horizon_close=horizon_close,
    )
