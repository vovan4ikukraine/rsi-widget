"""Shared candle-frame cleanup."""

from __future__ import annotations

import pandas as pd

OHLC = ("open", "high", "low", "close")


def empty_candles() -> pd.DataFrame:
    return pd.DataFrame(columns=["timestamp", "open", "high", "low", "close", "volume"])


def normalize_candles(frame: pd.DataFrame) -> pd.DataFrame:
    if frame is None or frame.empty:
        return empty_candles()
    out = frame.copy()
    missing = [name for name in ("timestamp", *OHLC) if name not in out.columns]
    if missing:
        raise ValueError(f"candles missing columns: {missing}")
    if "volume" not in out.columns:
        out["volume"] = 0.0
    for name in ("timestamp", *OHLC, "volume"):
        out[name] = pd.to_numeric(out[name], errors="coerce")
    out = out.dropna(subset=["timestamp", *OHLC])
    usable = (
        (out["open"] > 0)
        & (out["high"] > 0)
        & (out["low"] > 0)
        & (out["close"] > 0)
        & (out["high"] >= out["low"])
        & (out["high"] >= out[["open", "close"]].max(axis=1))
        & (out["low"] <= out[["open", "close"]].min(axis=1))
    )
    out = out.loc[usable, ["timestamp", "open", "high", "low", "close", "volume"]]
    out["volume"] = out["volume"].fillna(0.0)
    out["timestamp"] = out["timestamp"].astype("int64")
    out = out.sort_values("timestamp").drop_duplicates("timestamp", keep="last")
    return out.reset_index(drop=True)


def drop_forming_hour(frame: pd.DataFrame, now_ts: int) -> pd.DataFrame:
    """Drop the current hour. Its close is not known yet."""
    if frame.empty:
        return frame
    closed = frame["timestamp"] + 3600 <= int(now_ts)
    return frame.loc[closed].reset_index(drop=True)
