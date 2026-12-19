import json

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from ml import config
from ml.features.build import add_feature_columns, features_at
from ml.indicators.chart import add_chart_columns
from ml.lab.api import create_app
from ml.lab.service import LabService
from ml.lab.store import LabelStore


def _candles(n=220):
    rng = np.random.default_rng(2)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.008, n)))
    open_ = close * 1.001
    high = np.maximum(open_, close) * 1.002
    low = np.minimum(open_, close) * 0.998
    return pd.DataFrame(
        {
            "timestamp": 1_700_000_000 + np.arange(n) * 3600,
            "open": open_,
            "high": high,
            "low": low,
            "close": close,
            "volume": np.full(n, 1000.0),
        }
    )


def _lab(tmp_path, candles=None, outcome_2_0="win"):
    candles = _candles() if candles is None else candles
    raw = tmp_path / "raw"
    processed = tmp_path / "processed"
    raw.mkdir()
    processed.mkdir()
    candles.to_parquet(raw / "BTC-USD_1h.parquet", index=False)
    signal_ts = int(candles["timestamp"].iloc[150])
    pd.DataFrame(
        [
            {
                "symbol": "BTC-USD",
                "timeframe": "1h",
                "signal_ts": signal_ts,
                "outcome_1_5": "loss",
                "outcome_2_0": outcome_2_0,
                "mfe_r": 1.25,
                "mae_r": 0.4,
                "y_1_5": 0.0,
                "y_2_0": 1.0,
                "reached_2r": 1.0,
            }
        ]
    ).to_parquet(processed / "dataset_v1.parquet", index=False)
    store = LabelStore(tmp_path / "labels.sqlite")
    service = LabService(store, raw, processed, processed / "dataset_v1.parquet")
    return service, store, signal_ts, candles


def test_labels_do_not_rewrite_automatic_outcomes(tmp_path):
    service, store, signal_ts, candles = _lab(tmp_path)
    blind = service.chart("BTC-USD", "1h", signal_ts, reveal=False, before=100)
    assert blind["automatic"] is None
    assert blind["candles"][-1]["time"] == signal_ts
    assert all(bar["time"] <= signal_ts for bar in blind["candles"])
    assert len(blind["candles"]) == 101
    with pytest.raises(Exception):
        service.chart("BTC-USD", "1h", signal_ts, reveal=True)

    service.save_preliminary("BTC-USD", "1h", signal_ts, "Good", "all")
    service._dataset.loc[service._dataset["signal_ts"] == signal_ts, "outcome_2_0"] = "loss"
    service.save_preliminary("BTC-USD", "1h", signal_ts, "Bad", "all")
    saved = store.get("BTC-USD", "1h", signal_ts)
    assert saved["preliminary_label"] == "Bad"
    assert saved["automatic_outcome_2_0"] == "win"
    assert saved["automatic_outcome_1_5"] == "loss"
    assert saved["manual_label"] is None

    with pytest.raises(Exception):
        service.save_final("BTC-USD", "1h", signal_ts, "Good", "all")
    service.save_final("BTC-USD", "1h", signal_ts, "Skip", "all")
    skipped = store.get("BTC-USD", "1h", signal_ts)
    assert skipped["manual_label"] == "Skip"
    assert skipped["automatic_outcome_2_0"] == "win"

    revealed = service.reveal("BTC-USD", "1h", signal_ts, "all", before=100)
    assert revealed["revealed"] is True
    assert revealed["automatic"]["outcome_2_0"] == "win"
    assert revealed["candles"][-1]["time"] == int(candles["timestamp"].iloc[190])
    assert int(candles["timestamp"].iloc[191]) not in {bar["time"] for bar in revealed["candles"]}
    service.save_final("BTC-USD", "1h", signal_ts, "Good", "all")
    final = store.get("BTC-USD", "1h", signal_ts)
    assert final["manual_label"] == "Good"
    assert final["automatic_outcome_1_5"] == "loss"
    assert final["automatic_outcome_2_0"] == "win"
    features = json.loads(final["features_json"])
    assert tuple(features) == config.FEATURE_COLUMNS

    dataset_bytes = (tmp_path / "processed" / "dataset_v1.parquet").read_bytes()
    other_ts = int(candles["timestamp"].iloc[120])
    jumped = service.jump("BTC-USD", "1h", other_ts)
    assert jumped["source"] == "manual"
    assert jumped["automatic"] is None
    assert jumped["candles"][-1]["time"] == other_ts
    service.save_preliminary("BTC-USD", "1h", other_ts, "Review", "all")
    manual = store.get("BTC-USD", "1h", other_ts)
    assert manual["source"] == "manual"
    assert manual["automatic_outcome_2_0"] in {"win", "loss", "timeout", "open", "invalid"}
    assert (tmp_path / "processed" / "dataset_v1.parquet").read_bytes() == dataset_bytes


def test_chart_indicators_and_features_ignore_future_bars(tmp_path):
    candles = _candles()
    signal_index = 150
    original = add_chart_columns(candles)
    featured = features_at(add_feature_columns(candles), signal_index, "1h")
    mutated = candles.copy()
    mutated.loc[signal_index + 1 :, ["open", "high", "low", "close"]] *= 4
    changed = add_chart_columns(mutated)
    changed_features = features_at(add_feature_columns(mutated), signal_index, "1h")
    for column in ("rsi_6", "rsi_7", "rsi_14", "ema_200", "macd", "macd_hist", "stoch_k", "bb_upper", "atr_14"):
        left = original.loc[signal_index, column]
        right = changed.loc[signal_index, column]
        if pd.isna(left) and pd.isna(right):
            continue
        assert left == pytest.approx(right)
    for key, value in featured.items():
        other = changed_features[key]
        if isinstance(value, float) and np.isnan(value) and np.isnan(other):
            continue
        assert value == pytest.approx(other)


def test_api_requires_auth_and_hides_future(tmp_path):
    service, _store, signal_ts, _candles = _lab(tmp_path)
    app = create_app(service, "secret-token")
    client = TestClient(app)
    assert client.get("/api/bootstrap").status_code == 401
    denied = client.post("/api/login", json={"password": "nope"})
    assert denied.status_code == 401
    ok = client.post("/api/login", json={"password": "secret-token"})
    assert ok.status_code == 200
    chart = client.get("/api/chart", params={"symbol": "BTC-USD", "timeframe": "1h", "signal_ts": signal_ts})
    assert chart.status_code == 200
    body = chart.json()
    assert body["automatic"] is None
    assert body["candles"][-1]["time"] == signal_ts
    blocked = client.post(
        "/api/reveal",
        json={"symbol": "BTC-USD", "timeframe": "1h", "signal_ts": signal_ts},
    )
    assert blocked.status_code == 403
