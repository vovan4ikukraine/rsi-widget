import math

import numpy as np
import pandas as pd
import pytest

from ml import config
from ml.dataset import build_dataset
from ml.features.build import add_feature_columns, feature_matrix, features_at


def _same(left: dict, right: dict) -> None:
    assert left.keys() == right.keys()
    for key in left:
        x, y = left[key], right[key]
        if isinstance(x, float) and isinstance(y, float) and math.isnan(x) and math.isnan(y):
            continue
        assert x == pytest.approx(y), key


def _walk(n: int = 180, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, n)))
    open_ = close * (1 + rng.normal(0, 0.001, n))
    high = np.maximum(open_, close) * (1 + rng.uniform(0.0005, 0.003, n))
    low = np.minimum(open_, close) * (1 - rng.uniform(0.0005, 0.003, n))
    return pd.DataFrame(
        {
            "timestamp": 1_700_000_000 + np.arange(n) * 3600,
            "open": open_,
            "high": high,
            "low": low,
            "close": close,
            "volume": rng.uniform(500, 1500, n),
        }
    )


def test_feature_names_match_and_exclude_outcomes():
    config.validate_feature_names()
    frame = add_feature_columns(_walk())
    row = features_at(frame, 120, "1h")
    assert tuple(row) == config.FEATURE_COLUMNS
    assert set(config.FEATURE_COLUMNS).isdisjoint(config.LEAKAGE_COLUMNS)


def test_future_candles_do_not_change_features():
    raw = _walk()
    t = 120
    original = features_at(add_feature_columns(raw), t, "4h")
    mutated = raw.copy()
    mutated.loc[t + 1 :, ["open", "high", "low", "close"]] *= 10
    mutated.loc[t + 1 :, "volume"] = 0
    changed = features_at(add_feature_columns(mutated), t, "4h")
    _same(original, changed)

    past = raw.copy()
    past.loc[t, "close"] = past.loc[t, "close"] * 0.5
    past.loc[t, "low"] = min(past.loc[t, "low"], past.loc[t, "close"])
    past.loc[t, "high"] = max(past.loc[t, "high"], past.loc[t, "open"], past.loc[t, "close"])
    assert features_at(add_feature_columns(past), t, "1h")["rsi_6"] != pytest.approx(original["rsi_6"])


def _crash() -> pd.DataFrame:
    closes = [100.0] * 150
    price = 100.0
    for _ in range(12):
        price *= 0.94
        closes.append(price)
    closes.extend([price] * 55)
    close = np.array(closes)
    open_ = close * 1.001
    high = np.maximum(open_, close) * 1.0005
    low = np.minimum(open_, close) * 0.9995
    return pd.DataFrame(
        {
            "timestamp": 1_700_000_000 + np.arange(len(close)) * 3600,
            "open": open_,
            "high": high,
            "low": low,
            "close": close,
            "volume": np.where(np.arange(len(close)) % 2 == 0, 1000.0, 800.0),
        }
    )


def test_dataset_uses_next_open_and_hides_outcomes_from_x():
    raw = _crash()
    dataset = build_dataset(raw, "BTC-USD", "1h")
    assert len(dataset) >= 1
    matrix = feature_matrix(dataset)
    assert list(matrix.columns) == list(config.FEATURE_COLUMNS)
    for column in ("y_1_5", "mfe_r", "outcome_1_5", "manual_label", "entry_price"):
        assert column not in matrix.columns
    for row in dataset.itertuples(index=False):
        index = int(row.signal_index)
        anchor = float(raw.low.iloc[index - 19 : index + 1].min())
        assert row.swing_low == pytest.approx(anchor)
        assert row.sl_price == pytest.approx(anchor - 0.15 * row.atr_14)
        assert row.entry_price == pytest.approx(raw.loc[index + 1, "open"])
        assert row.signal_close == pytest.approx(raw.loc[index, "close"])
        assert row.entry_price != pytest.approx(row.signal_close)
        assert row.outcome_1_5 in {"win", "loss", "timeout", "open", "invalid"}
        assert row.manual_label == ""
        if row.overlapped:
            assert row.cluster_keep == 0
        else:
            assert row.cluster_keep == 1
        assert row.feature_set_version == "v1"
