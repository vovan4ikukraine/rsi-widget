"""Chart windows and label snapshots. The parquet dataset is read, never rewritten."""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from ml import config
from ml.data.candles import normalize_candles
from ml.data.yahoo import safe_symbol_name
from ml.dataset import evaluate_trade
from ml.features.build import add_feature_columns, features_at
from ml.indicators.chart import add_chart_columns
from ml.lab.store import LABELS, LabelStore

FILTERS = ("all", "unlabeled", "labeled", *LABELS)
CONTEXT_FIELDS = (
    "rsi_7",
    "rsi_14",
    "ema_20",
    "ema_50",
    "ema_100",
    "ema_200",
    "macd",
    "macd_signal",
    "macd_hist",
    "stoch_k",
    "stoch_d",
    "bb_upper",
    "bb_mid",
    "bb_lower",
    "atr_14",
)
_OUTCOME_KEYS = (
    "automatic_outcome_1_5",
    "automatic_outcome_2_0",
    "mfe_r",
    "mae_r",
    "y_1_5",
    "y_2_0",
    "reached_2r",
)


class LabError(Exception):
    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


def _num(value):
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _json_map(values: dict) -> str:
    clean = {}
    for key, value in values.items():
        if isinstance(value, float) and not math.isfinite(value):
            clean[key] = None
        elif value is None:
            clean[key] = None
        else:
            clean[key] = value
    return json.dumps(clean, separators=(",", ":"))


def _line(timestamps: np.ndarray, values: np.ndarray, start: int, end: int) -> list[dict]:
    points = []
    for i in range(start, end + 1):
        value = _num(values[i])
        if value is None:
            continue
        points.append({"time": int(timestamps[i]), "value": value})
    return points


class LabService:
    def __init__(
        self,
        store: LabelStore,
        raw_dir: Path | None = None,
        processed_dir: Path | None = None,
        dataset_path: Path | None = None,
    ) -> None:
        self.store = store
        self.raw_dir = Path(raw_dir or config.RAW_DIR)
        self.processed_dir = Path(processed_dir or config.PROCESSED_DIR)
        self.dataset_path = Path(dataset_path or (self.processed_dir / "dataset_v1.parquet"))
        self._frames: dict[tuple[str, str], pd.DataFrame] = {}
        self._features: dict[tuple[str, str], pd.DataFrame] = {}
        self._charts: dict[tuple[str, str], pd.DataFrame] = {}
        self._dataset: pd.DataFrame | None = None

    def available(self) -> list[dict]:
        found = []
        for symbol in config.SYMBOLS:
            timeframes = []
            if (self.raw_dir / f"{safe_symbol_name(symbol)}_1h.parquet").exists():
                timeframes.append("1h")
            if (self.processed_dir / f"{safe_symbol_name(symbol)}_4h.parquet").exists():
                timeframes.append("4h")
            if timeframes:
                found.append({"symbol": symbol, "timeframes": timeframes})
        return found

    def _dataset_frame(self) -> pd.DataFrame:
        if self._dataset is None:
            if self.dataset_path.exists():
                self._dataset = pd.read_parquet(self.dataset_path)
            else:
                self._dataset = pd.DataFrame()
        return self._dataset

    def _auto_rows(self, symbol: str, timeframe: str) -> list[dict]:
        frame = self._dataset_frame()
        if frame.empty or "signal_ts" not in frame.columns:
            return []
        mask = (frame["symbol"] == symbol) & (frame["timeframe"] == timeframe)
        rows = frame.loc[mask].sort_values("signal_ts")
        return [row._asdict() if hasattr(row, "_asdict") else row.to_dict() for _, row in rows.iterrows()]

    def _auto_by_ts(self, symbol: str, timeframe: str) -> dict[int, dict]:
        found = {}
        for row in self._auto_rows(symbol, timeframe):
            found[int(row["signal_ts"])] = row
        return found

    def _load(self, symbol: str, timeframe: str) -> None:
        key = (symbol, timeframe)
        if key in self._frames:
            return
        if timeframe == "1h":
            path = self.raw_dir / f"{safe_symbol_name(symbol)}_1h.parquet"
        elif timeframe == "4h":
            path = self.processed_dir / f"{safe_symbol_name(symbol)}_4h.parquet"
        else:
            raise LabError(f"unsupported timeframe: {timeframe}")
        if not path.exists():
            raise LabError(f"no candles for {symbol} {timeframe}", 404)
        frame = normalize_candles(pd.read_parquet(path))
        if frame.empty:
            raise LabError(f"no candles for {symbol} {timeframe}", 404)
        self._frames[key] = frame
        self._features[key] = add_feature_columns(frame)
        self._charts[key] = add_chart_columns(frame)

    def _index_of(self, symbol: str, timeframe: str, signal_ts: int) -> int:
        self._load(symbol, timeframe)
        timestamps = self._frames[(symbol, timeframe)]["timestamp"].to_numpy(dtype=np.int64)
        idx = int(np.searchsorted(timestamps, int(signal_ts), side="left"))
        if idx < len(timestamps) and int(timestamps[idx]) == int(signal_ts):
            return idx
        raise LabError("candle not found", 404)

    def _snap_index(self, symbol: str, timeframe: str, timestamp: int) -> int:
        self._load(symbol, timeframe)
        timestamps = self._frames[(symbol, timeframe)]["timestamp"].to_numpy(dtype=np.int64)
        idx = int(np.searchsorted(timestamps, int(timestamp), side="right")) - 1
        if idx < 0:
            raise LabError("no candle at that time", 404)
        return idx

    def points(self, symbol: str, timeframe: str, filter_name: str = "all") -> list[dict]:
        if filter_name not in FILTERS:
            raise LabError(f"unknown filter: {filter_name}")
        labels = self.store.list_symbol(symbol, timeframe)
        points = []
        seen = set()
        for row in self._auto_rows(symbol, timeframe):
            signal_ts = int(row["signal_ts"])
            seen.add(signal_ts)
            points.append(self._point(signal_ts, "automatic", labels.get(signal_ts)))
        for signal_ts, label in labels.items():
            if signal_ts not in seen:
                points.append(self._point(signal_ts, label.get("source") or "manual", label))
        points.sort(key=lambda item: item["signal_ts"])
        return [item for item in points if self._keep(item, filter_name)]

    def _point(self, signal_ts: int, source: str, label: dict | None) -> dict:
        return {
            "signal_ts": int(signal_ts),
            "source": source if label is None else label.get("source") or source,
            "automatic": source == "automatic" or (label or {}).get("source") == "automatic",
            "preliminary_label": None if label is None else label.get("preliminary_label"),
            "manual_label": None if label is None else label.get("manual_label") or None,
            "revealed": bool(label and label.get("revealed")),
            "in_store": label is not None,
        }

    def _keep(self, point: dict, filter_name: str) -> bool:
        final = point.get("manual_label") or ""
        if filter_name == "all":
            return point["automatic"] or point["in_store"]
        if filter_name == "unlabeled":
            return point["automatic"] and not final
        if filter_name == "labeled":
            return bool(final)
        return final == filter_name

    def stats(self, symbol: str, timeframe: str) -> dict:
        points = self.points(symbol, timeframe, "all")
        automatic = [item for item in points if item["automatic"]]
        finals = [item["manual_label"] for item in points if item.get("manual_label")]
        by_label = {label: finals.count(label) for label in LABELS}
        preliminary_only = sum(
            1 for item in points if item.get("preliminary_label") and not item.get("manual_label")
        )
        return {
            "automatic": len(automatic),
            "labeled": sum(1 for item in automatic if item.get("manual_label")),
            "unlabeled": sum(1 for item in automatic if not item.get("manual_label")),
            "preliminary_only": preliminary_only,
            "manual_only": sum(1 for item in points if not item["automatic"]),
            "by_label": by_label,
        }

    def _neighbors(self, symbol: str, timeframe: str, signal_ts: int, filter_name: str) -> dict:
        times = [item["signal_ts"] for item in self.points(symbol, timeframe, filter_name)]
        previous = max((item for item in times if item < signal_ts), default=None)
        nxt = min((item for item in times if item > signal_ts), default=None)
        if signal_ts in times:
            position = times.index(signal_ts) + 1
            total = len(times)
        else:
            position = None
            total = len(times)
        return {"prev_ts": previous, "next_ts": nxt, "position": position, "total": total}

    def chart(
        self,
        symbol: str,
        timeframe: str,
        signal_ts: int,
        *,
        reveal: bool = False,
        before: int = 100,
        filter_name: str = "all",
        remember: bool = True,
    ) -> dict:
        index = self._index_of(symbol, timeframe, signal_ts)
        return self._chart_at(symbol, timeframe, index, reveal, before, filter_name, remember)

    def jump(
        self,
        symbol: str,
        timeframe: str,
        timestamp: int,
        *,
        before: int = 100,
        filter_name: str = "all",
    ) -> dict:
        index = self._snap_index(symbol, timeframe, timestamp)
        return self._chart_at(symbol, timeframe, index, False, before, filter_name, True)

    def _chart_at(
        self,
        symbol: str,
        timeframe: str,
        index: int,
        reveal: bool,
        before: int,
        filter_name: str,
        remember: bool,
    ) -> dict:
        if filter_name not in FILTERS:
            raise LabError(f"unknown filter: {filter_name}")
        before = max(1, min(int(before), 20000))
        key = (symbol, timeframe)
        frame = self._frames[key]
        chart = self._charts[key]
        signal_ts = int(frame["timestamp"].iloc[index])
        saved = self.store.get(symbol, timeframe, signal_ts)
        if reveal and (saved is None or not saved.get("revealed")):
            raise LabError("open the future only after a preliminary label", 403)
        start = max(0, index - before)
        end = index + config.HORIZON if reveal else index
        end = min(end, len(frame) - 1)
        timestamps = frame["timestamp"].to_numpy(dtype=np.int64)
        candles = []
        for i in range(start, end + 1):
            row = frame.iloc[i]
            candles.append(
                {
                    "time": int(row["timestamp"]),
                    "open": float(row["open"]),
                    "high": float(row["high"]),
                    "low": float(row["low"]),
                    "close": float(row["close"]),
                    "volume": float(row["volume"]),
                }
            )
        trade = self._trade_snapshot(symbol, timeframe, index)
        shown = saved if saved is not None else None
        payload = {
            "symbol": symbol,
            "timeframe": timeframe,
            "signal_ts": signal_ts,
            "signal_index": index,
            "entry_ts": trade["entry_ts"],
            "entry_price": trade["entry_price"],
            "source": (shown or {}).get("source") or trade["source"],
            "blind": not reveal,
            "revealed": bool(reveal),
            "preliminary_label": None if shown is None else shown.get("preliminary_label"),
            "manual_label": None if shown is None else shown.get("manual_label") or None,
            "levels": {
                "sl": trade["sl_price"],
                "tp_1_5": trade["tp_1_5"],
                "tp_2_0": trade["tp_2_0"],
                "swing_low": trade["swing_low"],
            },
            "automatic": self._public_outcome(shown if shown is not None else trade, reveal),
            "candles": candles,
            "ema20": _line(timestamps, chart["ema_20"].to_numpy(), start, end),
            "ema50": _line(timestamps, chart["ema_50"].to_numpy(), start, end),
            "ema100": _line(timestamps, chart["ema_100"].to_numpy(), start, end),
            "ema200": _line(timestamps, chart["ema_200"].to_numpy(), start, end),
            "bb_upper": _line(timestamps, chart["bb_upper"].to_numpy(), start, end),
            "bb_mid": _line(timestamps, chart["bb_mid"].to_numpy(), start, end),
            "bb_lower": _line(timestamps, chart["bb_lower"].to_numpy(), start, end),
            "rsi6": _line(timestamps, chart["rsi_6"].to_numpy(), start, end),
            "rsi7": _line(timestamps, chart["rsi_7"].to_numpy(), start, end),
            "rsi14": _line(timestamps, chart["rsi_14"].to_numpy(), start, end),
            "macd": _line(timestamps, chart["macd"].to_numpy(), start, end),
            "macd_signal": _line(timestamps, chart["macd_signal"].to_numpy(), start, end),
            "macd_hist": _line(timestamps, chart["macd_hist"].to_numpy(), start, end),
            "stoch_k": _line(timestamps, chart["stoch_k"].to_numpy(), start, end),
            "stoch_d": _line(timestamps, chart["stoch_d"].to_numpy(), start, end),
            "atr_at_signal": _num(chart["atr_14"].iloc[index]),
            "markers": self._markers(symbol, timeframe, start, end),
            "stats": self.stats(symbol, timeframe),
            "nav": self._neighbors(symbol, timeframe, signal_ts, filter_name),
            "filter": filter_name,
        }
        if remember:
            self.store.set_state(symbol, timeframe, signal_ts, filter_name)
        return payload

    def _markers(self, symbol: str, timeframe: str, start: int, end: int) -> list[dict]:
        frame = self._frames[(symbol, timeframe)]
        start_ts = int(frame["timestamp"].iloc[start])
        end_ts = int(frame["timestamp"].iloc[end])
        markers = []
        for row in self._auto_rows(symbol, timeframe):
            signal_ts = int(row["signal_ts"])
            if start_ts <= signal_ts <= end_ts:
                markers.append({"time": signal_ts, "text": "RSI"})
        return markers

    def _trade_snapshot(self, symbol: str, timeframe: str, index: int) -> dict:
        frame = self._frames[(symbol, timeframe)]
        feature_frame = self._features[(symbol, timeframe)]
        signal_ts = int(frame["timestamp"].iloc[index])
        auto = self._auto_by_ts(symbol, timeframe).get(signal_ts)
        high = frame["high"].to_numpy(dtype=float)
        low = frame["low"].to_numpy(dtype=float)
        close = frame["close"].to_numpy(dtype=float)
        open_ = frame["open"].to_numpy(dtype=float)
        atr_values = feature_frame["atr_14"].to_numpy(dtype=float)
        computed = evaluate_trade(high, low, close, open_, atr_values, index)
        entry_index = index + 1
        entry_ts = int(frame["timestamp"].iloc[entry_index]) if entry_index < len(frame) else None
        if auto is not None:
            outcome = {
                "automatic_outcome_1_5": auto.get("outcome_1_5"),
                "automatic_outcome_2_0": auto.get("outcome_2_0"),
                "mfe_r": _num(auto.get("mfe_r")),
                "mae_r": _num(auto.get("mae_r")),
                "y_1_5": _num(auto.get("y_1_5")),
                "y_2_0": _num(auto.get("y_2_0")),
                "reached_2r": _num(auto.get("reached_2r")),
                "source": "automatic",
            }
        else:
            outcome = {
                "automatic_outcome_1_5": computed["outcome_1_5"],
                "automatic_outcome_2_0": computed["outcome_2_0"],
                "mfe_r": _num(computed["mfe_r"]),
                "mae_r": _num(computed["mae_r"]),
                "y_1_5": _num(computed["y_1_5"]),
                "y_2_0": _num(computed["y_2_0"]),
                "reached_2r": _num(computed["reached_2r"]),
                "source": "manual",
            }
        features = features_at(feature_frame, index, timeframe)
        chart = self._charts[(symbol, timeframe)]
        context = {name: _num(chart[name].iloc[index]) for name in CONTEXT_FIELDS}
        outcome.update(
            {
                "signal_ts": signal_ts,
                "signal_index": index,
                "entry_ts": entry_ts,
                "entry_price": _num(computed["entry_price"]),
                "sl_price": _num(computed["sl_price"]),
                "tp_1_5": _num(computed["tp_1_5"]),
                "tp_2_0": _num(computed["tp_2_0"]),
                "swing_low": _num(computed["swing_low"]),
                "features": features,
                "context": context,
            }
        )
        return outcome

    def _public_outcome(self, source: dict, reveal: bool) -> dict | None:
        if not reveal:
            return None
        return {
            "outcome_1_5": source.get("automatic_outcome_1_5", source.get("outcome_1_5")),
            "outcome_2_0": source.get("automatic_outcome_2_0", source.get("outcome_2_0")),
            "mfe_r": _num(source.get("mfe_r")),
            "mae_r": _num(source.get("mae_r")),
            "reached_2r": _num(source.get("reached_2r")),
        }

    def save_preliminary(self, symbol: str, timeframe: str, signal_ts: int, label: str, filter_name: str) -> dict:
        if label not in LABELS:
            raise LabError(f"unknown label: {label}")
        index = self._index_of(symbol, timeframe, signal_ts)
        trade = self._trade_snapshot(symbol, timeframe, index)
        saved = self.store.get(symbol, timeframe, int(trade["signal_ts"]))
        snapshot = {
            "symbol": symbol,
            "timeframe": timeframe,
            "signal_ts": trade["signal_ts"],
            "signal_index": trade["signal_index"],
            "entry_ts": trade["entry_ts"],
            "source": trade["source"] if saved is None else saved.get("source") or trade["source"],
            "preliminary_label": label,
            "features_json": _json_map(trade["features"]),
            "context_json": _json_map(trade["context"]),
        }
        if saved is None:
            for key in _OUTCOME_KEYS:
                snapshot[key] = trade[key]
            snapshot["entry_price"] = trade["entry_price"]
            snapshot["sl_price"] = trade["sl_price"]
            snapshot["tp_1_5"] = trade["tp_1_5"]
            snapshot["tp_2_0"] = trade["tp_2_0"]
        else:
            snapshot["preliminary_label"] = label
        self.store.save_preliminary(snapshot if saved is None else {**saved, "preliminary_label": label, "symbol": symbol, "timeframe": timeframe, "signal_ts": trade["signal_ts"]})
        return self.chart(symbol, timeframe, trade["signal_ts"], reveal=False, filter_name=filter_name)

    def reveal(self, symbol: str, timeframe: str, signal_ts: int, filter_name: str, before: int = 100) -> dict:
        try:
            self.store.mark_revealed(symbol, timeframe, signal_ts)
        except PermissionError as exc:
            raise LabError(str(exc), 403) from exc
        return self.chart(
            symbol, timeframe, signal_ts, reveal=True, before=before, filter_name=filter_name
        )

    def save_final(self, symbol: str, timeframe: str, signal_ts: int, label: str, filter_name: str, before: int = 100) -> dict:
        if label not in LABELS:
            raise LabError(f"unknown label: {label}")
        try:
            saved = self.store.save_final(symbol, timeframe, signal_ts, label)
        except PermissionError as exc:
            raise LabError(str(exc), 403) from exc
        return self.chart(
            symbol,
            timeframe,
            signal_ts,
            reveal=bool(saved.get("revealed")),
            before=before,
            filter_name=filter_name,
        )

    def initial(self) -> dict | None:
        symbols = self.available()
        state = self.store.get_state()
        if state and state.get("symbol") and state.get("signal_ts"):
            return {
                "symbol": state["symbol"],
                "timeframe": state["timeframe"],
                "signal_ts": int(state["signal_ts"]),
                "filter": state.get("filter_name") or "unlabeled",
            }
        if not symbols:
            return None
        symbol = symbols[0]["symbol"]
        timeframe = symbols[0]["timeframes"][0]
        points = self.points(symbol, timeframe, "unlabeled") or self.points(symbol, timeframe, "all")
        signal_ts = points[0]["signal_ts"] if points else None
        if signal_ts is None:
            self._load(symbol, timeframe)
            frame = self._frames[(symbol, timeframe)]
            if len(frame) <= config.MIN_SIGNAL_INDEX:
                return None
            signal_ts = int(frame["timestamp"].iloc[config.MIN_SIGNAL_INDEX])
        return {"symbol": symbol, "timeframe": timeframe, "signal_ts": signal_ts, "filter": "unlabeled"}
