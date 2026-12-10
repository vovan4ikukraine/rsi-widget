"""Sharp downward RSI crosses. Thresholds are config, not optimized here."""

from __future__ import annotations

import numpy as np

from ml import config


def _shift(values: np.ndarray, k: int) -> np.ndarray:
    out = np.full(values.shape[0], np.nan)
    if k <= 0:
        return values.astype(float, copy=True)
    if k < values.shape[0]:
        out[k:] = values[:-k]
    return out


def find_signal_indices(
    rsi: np.ndarray,
    *,
    level: float | None = None,
    drop_points: float | None = None,
    sharp_window: int | None = None,
    slope_window: int | None = None,
    slope_max: float | None = None,
    min_index: int | None = None,
) -> list[int]:
    """Indices where RSI crossed down through `level` and the drop is sharp."""
    level = config.RSI_LEVEL if level is None else level
    drop_points = config.SHARP_DROP_POINTS if drop_points is None else drop_points
    sharp_window = config.SHARP_WINDOW if sharp_window is None else sharp_window
    slope_window = config.SLOPE_WINDOW if slope_window is None else slope_window
    slope_max = config.SLOPE_MAX if slope_max is None else slope_max
    min_index = config.MIN_SIGNAL_INDEX if min_index is None else min_index

    values = np.asarray(rsi, dtype=float)
    if values.size == 0:
        return []
    prev = _shift(values, 1)
    dropped = _shift(values, sharp_window) - values
    slope = (values - _shift(values, slope_window)) / float(slope_window)

    cross = np.isfinite(prev) & np.isfinite(values) & (prev >= level) & (values < level)
    sharp = (np.isfinite(dropped) & (dropped >= drop_points)) | (
        np.isfinite(slope) & (slope < slope_max)
    )
    eligible = np.arange(values.shape[0]) >= max(min_index, sharp_window, slope_window)
    mask = cross & sharp & eligible
    return [int(i) for i in np.flatnonzero(mask)]


def mark_clusters(indices: list[int], horizon: int | None = None) -> list[dict]:
    """Keep the first signal of a cluster. Later signals inside its horizon overlap."""
    horizon = config.HORIZON if horizon is None else horizon
    rows: list[dict] = []
    last_keep: int | None = None
    cluster_id = -1
    for index in indices:
        if last_keep is None or index > last_keep + horizon:
            cluster_id += 1
            last_keep = index
            overlapped = 0
            keep = 1
        else:
            overlapped = 1
            keep = 0
        rows.append(
            {
                "signal_index": int(index),
                "overlapped": overlapped,
                "cluster_keep": keep,
                "cluster_id": cluster_id,
            }
        )
    return rows
