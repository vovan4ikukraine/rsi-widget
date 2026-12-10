"""Tabular features from candles up to and including the signal close."""

from __future__ import annotations

import math
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from ml import config
from ml.indicators.ta import adx, atr, bb_width, ema, rsi_wilder
from ml.structure import swing_high, swing_low


def add_feature_columns(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.copy()
    close = out["close"].to_numpy(dtype=float)
    high = out["high"].to_numpy(dtype=float)
    low = out["low"].to_numpy(dtype=float)
    volume = out["volume"].to_numpy(dtype=float)
    out["rsi_6"] = rsi_wilder(close, config.RSI_PERIOD)
    for period in config.EMA_PERIODS:
        out[f"ema_{period}"] = ema(close, period)
    out["atr_14"] = atr(high, low, close, config.ATR_PERIOD)
    out["adx_14"] = adx(high, low, close, config.ADX_PERIOD)
    out["bb_width_20"] = bb_width(close, config.BB_PERIOD, config.BB_K)
    out["volume_sma_20"] = pd.Series(volume).rolling(config.VOLUME_SMA).mean().to_numpy()
    return out


def _finite(value: float) -> float:
    if value is None or not isinstance(value, (int, float)) or not math.isfinite(value):
        return float("nan")
    return float(value)


def _at(values: np.ndarray, i: int, t: int) -> float:
    if i < 0 or i > t:
        raise IndexError(f"feature index {i} is outside candles known at {t}")
    return float(values[i])


def regime_of(adx_value: float, slope_sign: float) -> str:
    if not math.isfinite(adx_value):
        return "unknown"
    if adx_value < config.ADX_SIDEWAYS_MAX or not math.isfinite(slope_sign) or slope_sign == 0:
        return "sideways"
    return "up" if slope_sign > 0 else "down"


def features_at(frame: pd.DataFrame, t: int, timeframe: str) -> dict:
    """Features for candle `t`. Reads no index greater than `t`."""
    if timeframe not in ("1h", "4h"):
        raise ValueError(f"unsupported timeframe: {timeframe}")
    if t < 0 or t >= len(frame):
        raise IndexError(t)

    close = frame["close"].to_numpy(dtype=float)
    open_ = frame["open"].to_numpy(dtype=float)
    high = frame["high"].to_numpy(dtype=float)
    low = frame["low"].to_numpy(dtype=float)
    volume = frame["volume"].to_numpy(dtype=float)
    rsi = frame["rsi_6"].to_numpy(dtype=float)
    atr_values = frame["atr_14"].to_numpy(dtype=float)
    adx_values = frame["adx_14"].to_numpy(dtype=float)
    bb = frame["bb_width_20"].to_numpy(dtype=float)
    vol_sma = frame["volume_sma_20"].to_numpy(dtype=float)

    rsi_t = _at(rsi, t, t)
    rsi_prev = _at(rsi, t - 1, t) if t >= 1 else float("nan")

    def slope(window: int) -> float:
        if t < window or not math.isfinite(rsi_t) or not math.isfinite(_at(rsi, t - window, t)):
            return float("nan")
        return (rsi_t - _at(rsi, t - window, t)) / window

    def drop(window: int) -> float:
        if t < window or not math.isfinite(rsi_t) or not math.isfinite(_at(rsi, t - window, t)):
            return float("nan")
        return _at(rsi, t - window, t) - rsi_t

    close_t = _at(close, t, t)
    row: dict[str, float] = {
        "rsi_6": rsi_t,
        "rsi_6_prev": rsi_prev,
        "rsi_slope_1": slope(1),
        "rsi_slope_3": slope(3),
        "rsi_slope_5": slope(5),
        "rsi_drop_3": drop(3),
        "rsi_drop_5": drop(5),
        "distance_below_20": config.RSI_LEVEL - rsi_t if math.isfinite(rsi_t) else float("nan"),
    }

    for period in config.EMA_PERIODS:
        ema_values = frame[f"ema_{period}"].to_numpy(dtype=float)
        ema_t = _at(ema_values, t, t)
        if math.isfinite(ema_t) and close_t:
            row[f"ema_{period}_dist_pct"] = (close_t - ema_t) / close_t * 100.0
            row[f"above_ema_{period}"] = 1.0 if close_t > ema_t else 0.0
        else:
            row[f"ema_{period}_dist_pct"] = float("nan")
            row[f"above_ema_{period}"] = float("nan")
        if t >= config.SLOPE_LOOKBACK and math.isfinite(ema_t) and close_t:
            ema_prev = _at(ema_values, t - config.SLOPE_LOOKBACK, t)
            row[f"ema_{period}_slope"] = (
                (ema_t - ema_prev) / close_t * 100.0 if math.isfinite(ema_prev) else float("nan")
            )
        else:
            row[f"ema_{period}_slope"] = float("nan")

    atr_t = _at(atr_values, t, t)
    row["atr_14"] = atr_t
    row["atr_pct"] = atr_t / close_t * 100.0 if math.isfinite(atr_t) and close_t else float("nan")
    row["bb_width_20"] = _at(bb, t, t)
    row["volume"] = _at(volume, t, t)
    sma = _at(vol_sma, t, t)
    row["volume_sma_20"] = sma
    row["rel_volume"] = row["volume"] / sma if math.isfinite(sma) and sma > 0 else float("nan")
    row["drop_rel_volume"] = _drop_rel_volume(open_, close, volume, t, sma)

    for lag in (1, 3, 5, 10, 20):
        if t >= lag and close_t and math.isfinite(_at(close, t - lag, t)) and _at(close, t - lag, t) != 0:
            row[f"ret_{lag}"] = (close_t / _at(close, t - lag, t) - 1.0) * 100.0
        else:
            row[f"ret_{lag}"] = float("nan")

    open_t = _at(open_, t, t)
    high_t = _at(high, t, t)
    low_t = _at(low, t, t)
    if close_t:
        row["body_pct"] = (close_t - open_t) / close_t * 100.0
        row["upper_wick_pct"] = (high_t - max(open_t, close_t)) / close_t * 100.0
        row["lower_wick_pct"] = (min(open_t, close_t) - low_t) / close_t * 100.0
    else:
        row["body_pct"] = float("nan")
        row["upper_wick_pct"] = float("nan")
        row["lower_wick_pct"] = float("nan")

    if t >= 19:
        window_high = float(np.max(high[t - 19 : t + 1]))
        window_low = float(np.min(low[t - 19 : t + 1]))
        span = window_high - window_low
        row["range_pos_20"] = (close_t - window_low) / span if span > 0 else 0.5
    else:
        row["range_pos_20"] = float("nan")

    swing_l = swing_low(low, t, config.SWING_LOOKBACK, config.SWING_LEFT, config.SWING_RIGHT)
    swing_h = swing_high(high, t, config.SWING_LOOKBACK, config.SWING_LEFT, config.SWING_RIGHT)
    row["dist_swing_low_pct"] = (
        (close_t - swing_l) / close_t * 100.0 if swing_l is not None and close_t else float("nan")
    )
    row["dist_swing_high_pct"] = (
        (swing_h - close_t) / close_t * 100.0 if swing_h is not None and close_t else float("nan")
    )

    adx_t = _at(adx_values, t, t)
    row["adx_14"] = adx_t
    slope_50 = row["ema_50_slope"]
    if not math.isfinite(slope_50):
        row["ema_50_slope_sign"] = float("nan")
    elif slope_50 > 0:
        row["ema_50_slope_sign"] = 1.0
    elif slope_50 < 0:
        row["ema_50_slope_sign"] = -1.0
    else:
        row["ema_50_slope_sign"] = 0.0

    ts = int(frame["timestamp"].iloc[t])
    moment = datetime.fromtimestamp(ts, tz=timezone.utc)
    row["hour_utc"] = float(moment.hour)
    row["dow"] = float(moment.weekday())
    row["timeframe_1h"] = 1.0 if timeframe == "1h" else 0.0
    row["timeframe_4h"] = 1.0 if timeframe == "4h" else 0.0

    ordered = {name: _finite(row[name]) for name in config.FEATURE_COLUMNS}
    return ordered


def _drop_rel_volume(
    open_: np.ndarray,
    close: np.ndarray,
    volume: np.ndarray,
    t: int,
    sma: float,
) -> float:
    if not math.isfinite(sma) or sma <= 0 or t < 1:
        return float("nan")
    start = max(0, t - 4)
    down = []
    for i in range(start, t + 1):
        if _at(close, i, t) < _at(open_, i, t):
            down.append(_at(volume, i, t))
    if not down:
        return float("nan")
    return float(np.mean(down[-3:])) / sma


def feature_matrix(frame: pd.DataFrame) -> pd.DataFrame:
    config.validate_feature_names()
    missing = [name for name in config.FEATURE_COLUMNS if name not in frame.columns]
    if missing:
        raise KeyError(f"missing features: {missing}")
    leaked = [name for name in config.FEATURE_COLUMNS if name in config.LEAKAGE_COLUMNS]
    if leaked:
        raise ValueError(f"leakage columns in X: {leaked}")
    return frame.loc[:, list(config.FEATURE_COLUMNS)].copy()
