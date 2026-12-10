"""Locked rules for the RSI bounce dataset (feature set v1).

A candidate is a closed candle where RSI crosses down through 20 and the drop is sharp.
The fill is the next candle's open. The stop sits under the strongest recent swing low.
1% account risk is position sizing: it is not a feature and not a label.
"""

from __future__ import annotations

from pathlib import Path

FEATURE_SET_VERSION = "v1"

RSI_PERIOD = 6
RSI_LEVEL = 20.0

# Bars strictly before the signal candle that the model is allowed to see.
LOOKBACK = 80
# EMA 100 needs a longer warmup than LOOKBACK, so signals start once it exists.
MIN_SIGNAL_INDEX = 100

HORIZON = 40

SHARP_DROP_POINTS = 12.0
SHARP_WINDOW = 5
SLOPE_WINDOW = 4
SLOPE_MAX = -3.0

SWING_LOOKBACK = 20
SWING_LEFT = 2
SWING_RIGHT = 2
ATR_PERIOD = 14
ATR_BUFFER = 0.15

TARGET_PRIMARY = 1.5
TARGET_SECONDARY = 2.0

# Round-trip cost is applied only in the expectancy report, never to the label.
COST_BPS_PER_SIDE = 5.0

ADX_PERIOD = 14
ADX_SIDEWAYS_MAX = 20.0
EMA_PERIODS = (20, 50, 100)
BB_PERIOD = 20
BB_K = 2.0
VOLUME_SMA = 20
SLOPE_LOOKBACK = 5

HISTORY_DAYS = 730

SYMBOLS = (
    "BTC-USD",
    "ETH-USD",
    "GC=F",
    "SI=F",
    "^GSPC",
    "^DJI",
    "^IXIC",
    "EURUSD=X",
    "GBPUSD=X",
    "USDJPY=X",
    "AUDUSD=X",
    "USDCHF=X",
    "USDCAD=X",
)

PACKAGE_DIR = Path(__file__).resolve().parent
DATA_DIR = PACKAGE_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"

FEATURE_COLUMNS = (
    "rsi_6",
    "rsi_6_prev",
    "rsi_slope_1",
    "rsi_slope_3",
    "rsi_slope_5",
    "rsi_drop_3",
    "rsi_drop_5",
    "distance_below_20",
    "ema_20_dist_pct",
    "ema_50_dist_pct",
    "ema_100_dist_pct",
    "ema_20_slope",
    "ema_50_slope",
    "ema_100_slope",
    "above_ema_20",
    "above_ema_50",
    "above_ema_100",
    "atr_14",
    "atr_pct",
    "bb_width_20",
    "volume",
    "volume_sma_20",
    "rel_volume",
    "drop_rel_volume",
    "ret_1",
    "ret_3",
    "ret_5",
    "ret_10",
    "ret_20",
    "body_pct",
    "upper_wick_pct",
    "lower_wick_pct",
    "range_pos_20",
    "dist_swing_low_pct",
    "dist_swing_high_pct",
    "adx_14",
    "ema_50_slope_sign",
    "hour_utc",
    "dow",
    "timeframe_1h",
    "timeframe_4h",
)

# Present on each dataset row, never passed to a model as X.
LEAKAGE_COLUMNS = (
    "outcome_1_5",
    "outcome_2_0",
    "y_1_5",
    "y_2_0",
    "reached_2r",
    "mfe_r",
    "mae_r",
    "bars_to_outcome",
    "horizon_close",
    "manual_label",
    "entry_price",
    "sl_price",
    "tp_1_5",
    "tp_2_0",
    "risk_distance",
    "regime",
)

_FORBIDDEN_PARTS = {
    "future",
    "mfe",
    "mae",
    "outcome",
    "label",
    "horizon",
    "reached",
    "manual",
    "entry",
}
_FORBIDDEN_PREFIXES = {"y", "tp", "sl"}


def parameters() -> dict:
    return {
        "feature_set_version": FEATURE_SET_VERSION,
        "rsi_period": RSI_PERIOD,
        "rsi_level": RSI_LEVEL,
        "lookback": LOOKBACK,
        "min_signal_index": MIN_SIGNAL_INDEX,
        "horizon": HORIZON,
        "sharp_drop_points": SHARP_DROP_POINTS,
        "sharp_window": SHARP_WINDOW,
        "slope_window": SLOPE_WINDOW,
        "slope_max": SLOPE_MAX,
        "swing_lookback": SWING_LOOKBACK,
        "swing_left": SWING_LEFT,
        "swing_right": SWING_RIGHT,
        "atr_period": ATR_PERIOD,
        "atr_buffer": ATR_BUFFER,
        "target_primary": TARGET_PRIMARY,
        "target_secondary": TARGET_SECONDARY,
        "cost_bps_per_side": COST_BPS_PER_SIDE,
        "adx_sideways_max": ADX_SIDEWAYS_MAX,
        "history_days": HISTORY_DAYS,
        "symbols": list(SYMBOLS),
    }


def validate_feature_names(columns: tuple[str, ...] | list[str] = FEATURE_COLUMNS) -> None:
    leaked = set(columns) & set(LEAKAGE_COLUMNS)
    if leaked:
        raise ValueError(f"feature list contains outcome columns: {sorted(leaked)}")
    bad = []
    for name in columns:
        parts = name.lower().split("_")
        if parts[0] in _FORBIDDEN_PREFIXES or any(part in _FORBIDDEN_PARTS for part in parts):
            bad.append(name)
    if bad:
        raise ValueError(f"feature names look like future or label fields: {bad}")
