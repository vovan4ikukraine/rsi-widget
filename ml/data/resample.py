"""Build 4h candles from closed 1h candles. Missing hours are not invented."""

from __future__ import annotations

import pandas as pd

from ml.data.candles import empty_candles, normalize_candles

FOUR_HOURS = 4 * 3600


def resample_4h(candles: pd.DataFrame) -> pd.DataFrame:
    frame = normalize_candles(candles)
    if frame.empty:
        return empty_candles()

    work = frame.copy()
    work["bucket"] = (work["timestamp"] // FOUR_HOURS) * FOUR_HOURS
    rows = []
    for bucket, group in work.groupby("bucket", sort=True):
        group = group.sort_values("timestamp")
        rows.append(
            {
                "timestamp": int(bucket),
                "open": float(group["open"].iloc[0]),
                "high": float(group["high"].max()),
                "low": float(group["low"].min()),
                "close": float(group["close"].iloc[-1]),
                "volume": float(group["volume"].sum()),
            }
        )
    if not rows:
        return empty_candles()

    last_ts = int(work["timestamp"].max())
    closed = [row for row in rows if row["timestamp"] + FOUR_HOURS <= last_ts + 3600]
    if not closed:
        return empty_candles()
    return pd.DataFrame(closed)
