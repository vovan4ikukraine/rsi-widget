"""Join sharp crosses, objective outcomes, and causal features into one table."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from ml import config
from ml.data.candles import normalize_candles
from ml.features.build import add_feature_columns, features_at, regime_of
from ml.labeling.candidates import find_signal_indices, mark_clusters
from ml.labeling.outcomes import PathResult, label_path, stop_from_swing
from ml.structure import lowest_low

META_COLUMNS = (
    "symbol",
    "timeframe",
    "feature_set_version",
    "signal_index",
    "signal_ts",
    "entry_ts",
    "entry_price",
    "signal_close",
    "swing_low",
    "sl_price",
    "risk_distance",
    "tp_1_5",
    "tp_2_0",
    "outcome_1_5",
    "outcome_2_0",
    "y_1_5",
    "y_2_0",
    "reached_2r",
    "mfe_r",
    "mae_r",
    "bars_to_outcome",
    "horizon_close",
    "overlapped",
    "cluster_keep",
    "cluster_id",
    "regime",
    "manual_label",
)


def dataset_columns() -> list[str]:
    return list(META_COLUMNS) + list(config.FEATURE_COLUMNS)


def empty_dataset() -> pd.DataFrame:
    return pd.DataFrame(columns=dataset_columns())


def evaluate_trade(high, low, close, open_, atr_values, t: int) -> dict:
    """Outcome of a long trade whose signal is candle `t`.

    The entry is the next open. The stop and targets use only information
    known once that open prints. Later candles are read solely to score the path.
    """
    horizon = config.HORIZON
    entry_index = t + 1
    n = len(close)
    has_horizon = entry_index + horizon <= n
    entry_price = float(open_[entry_index]) if entry_index < n else float("nan")
    swing = lowest_low(low, t, config.SWING_LOOKBACK)
    atr_t = float(atr_values[t]) if t < len(atr_values) else float("nan")
    if swing is None or not math.isfinite(atr_t):
        sl = float("nan")
    else:
        sl = stop_from_swing(swing, atr_t)
    if math.isfinite(entry_price) and math.isfinite(sl):
        risk = entry_price - sl
        tp_15 = entry_price + config.TARGET_PRIMARY * risk
        tp_2 = entry_price + config.TARGET_SECONDARY * risk
    else:
        risk = float("nan")
        tp_15 = float("nan")
        tp_2 = float("nan")

    if not has_horizon:
        result = PathResult("open", "open", None, None, None, None, None, None, None)
    elif not math.isfinite(entry_price) or not math.isfinite(sl):
        result = PathResult("invalid", "invalid", None, None, None, None, None, None, None)
    else:
        result = label_path(high, low, close, entry_index, entry_price, sl, horizon=horizon)

    fields = _result_fields(result)
    fields.update(
        {
            "entry_price": entry_price,
            "swing_low": swing,
            "sl_price": sl,
            "risk_distance": risk,
            "tp_1_5": tp_15,
            "tp_2_0": tp_2,
        }
    )
    return fields


def _result_fields(result: PathResult) -> dict:
    return {
        "outcome_1_5": result.outcome_1_5,
        "outcome_2_0": result.outcome_2_0,
        "y_1_5": result.y_1_5,
        "y_2_0": result.y_2_0,
        "reached_2r": result.reached_2r,
        "mfe_r": result.mfe_r,
        "mae_r": result.mae_r,
        "bars_to_outcome": result.bars_to_outcome,
        "horizon_close": result.horizon_close,
    }


def build_dataset(candles: pd.DataFrame, symbol: str, timeframe: str) -> pd.DataFrame:
    frame = normalize_candles(candles)
    if frame.empty:
        return empty_dataset()
    enriched = add_feature_columns(frame)
    signals = find_signal_indices(enriched["rsi_6"].to_numpy(dtype=float))
    clusters = {row["signal_index"]: row for row in mark_clusters(signals)}
    high = enriched["high"].to_numpy(dtype=float)
    low = enriched["low"].to_numpy(dtype=float)
    close = enriched["close"].to_numpy(dtype=float)
    open_ = enriched["open"].to_numpy(dtype=float)
    atr_values = enriched["atr_14"].to_numpy(dtype=float)
    timestamps = enriched["timestamp"].to_numpy(dtype=np.int64)
    rows: list[dict] = []

    for t in signals:
        cluster = clusters[t]
        feats = features_at(enriched, t, timeframe)
        trade = evaluate_trade(high, low, close, open_, atr_values, t)
        entry_index = t + 1
        entry_price = trade["entry_price"]
        row = {
            "symbol": symbol,
            "timeframe": timeframe,
            "feature_set_version": config.FEATURE_SET_VERSION,
            "signal_index": t,
            "signal_ts": int(timestamps[t]),
            "entry_ts": int(timestamps[entry_index]) if entry_index < len(enriched) else None,
            "entry_price": entry_price,
            "signal_close": float(close[t]),
            "swing_low": trade["swing_low"],
            "sl_price": trade["sl_price"],
            "risk_distance": trade["risk_distance"],
            "tp_1_5": trade["tp_1_5"],
            "tp_2_0": trade["tp_2_0"],
            "overlapped": cluster["overlapped"],
            "cluster_keep": cluster["cluster_keep"],
            "cluster_id": cluster["cluster_id"],
            "regime": regime_of(feats["adx_14"], feats["ema_50_slope_sign"]),
            "manual_label": "",
        }
        for key in (
            "outcome_1_5",
            "outcome_2_0",
            "y_1_5",
            "y_2_0",
            "reached_2r",
            "mfe_r",
            "mae_r",
            "bars_to_outcome",
            "horizon_close",
        ):
            row[key] = trade[key]
        row.update(feats)
        rows.append(row)

    if not rows:
        return empty_dataset()
    return pd.DataFrame(rows, columns=dataset_columns())


def build_symbol_datasets(series: list[tuple[str, str, pd.DataFrame]]) -> pd.DataFrame:
    frames = []
    for symbol, timeframe, candles in series:
        built = build_dataset(candles, symbol, timeframe)
        if len(built):
            frames.append(built)
    if not frames:
        return empty_dataset()
    return pd.concat(frames, ignore_index=True)
