import numpy as np
import pytest

from ml.labeling.candidates import find_signal_indices, mark_clusters
from ml.labeling.outcomes import label_path, stop_from_swing
from ml.structure import lowest_low, swing_low


def test_hill_is_rejected_and_sharp_drop_is_kept():
    rsi = np.full(30, 40.0)
    rsi[10:16] = [28, 26, 24, 22, 21, 19]
    assert find_signal_indices(rsi, min_index=0) == []

    sharp = np.full(30, 40.0)
    sharp[20:26] = [40, 38, 36, 30, 22, 18]
    assert find_signal_indices(sharp, min_index=0) == [25]


def test_slope_alone_can_qualify():
    rsi = np.full(30, 50.0)
    rsi[10:16] = [25, 40, 32, 28, 24, 18]
    assert find_signal_indices(rsi, min_index=0) == [15]


def test_touch_of_20_crosses_down_and_min_index_filters():
    rsi = np.full(20, 40.0)
    rsi[10] = 20.0
    rsi[11] = 19.0
    assert find_signal_indices(rsi, min_index=0) == [11]
    assert find_signal_indices(rsi, min_index=12) == []


def test_clusters_keep_only_the_first_signal_inside_the_horizon():
    rows = mark_clusters([100, 140, 141], horizon=40)
    assert [(row["signal_index"], row["overlapped"], row["cluster_keep"], row["cluster_id"]) for row in rows] == [
        (100, 0, 1, 0),
        (140, 1, 0, 0),
        (141, 0, 1, 1),
    ]


def test_stop_anchor_includes_the_signal_candle_low():
    low = np.array([5, 4, 3, 4, 1.5], dtype=float)
    assert lowest_low(low, t=4, lookback=4) == 1.5
    assert stop_from_swing(1.5, 1.0, 0.15) == pytest.approx(1.35)


def test_stop_sits_under_the_lowest_confirmed_swing():
    low = np.array(
        [5, 5, 5, 5, 3, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 1, 5],
        dtype=float,
    )
    assert swing_low(low, t=20, lookback=20, left=2, right=2) == 3.0
    assert stop_from_swing(100, 10, 0.15) == 98.5


def test_fallback_swing_is_the_window_min_and_ignores_the_signal_bar():
    low = np.arange(20, 0, -1, dtype=float)
    low = np.append(low, 0.0)
    assert swing_low(low, t=20, lookback=20, left=2, right=2) == 1.0


def _path(highs, lows, closes, entry_index=0, entry=100.0, sl=99.0, horizon=4):
    return label_path(
        np.array(highs, dtype=float),
        np.array(lows, dtype=float),
        np.array(closes, dtype=float),
        entry_index,
        entry,
        sl,
        horizon=horizon,
    )


def test_target_before_stop_and_mfe_stops_at_the_exit_bar():
    result = _path(
        [100.4, 101.6, 102.2, 100.2],
        [99.5, 99.6, 99.7, 99.5],
        [100.2, 101.4, 102.0, 100.1],
    )
    assert result.outcome_1_5 == "win"
    assert result.outcome_2_0 == "win"
    assert result.y_1_5 == 1.0
    assert result.reached_2r == 1.0
    assert result.bars_to_outcome == 2
    assert result.mfe_r == pytest.approx(1.6)


def test_stop_before_target():
    result = _path(
        [100.2, 100.1, 100.1, 100.1],
        [98.5, 99.5, 99.5, 99.5],
        [99.0, 100.0, 100.0, 100.0],
    )
    assert result.outcome_1_5 == "loss"
    assert result.outcome_2_0 == "loss"
    assert result.y_1_5 == 0.0
    assert result.reached_2r == 0.0
    assert result.bars_to_outcome == 1
    assert result.mfe_r == pytest.approx(0.2)
    assert result.mae_r == pytest.approx(1.5)


def test_same_bar_stop_and_target_counts_as_stop():
    result = _path(
        [103.0, 100.0, 100.0, 100.0],
        [98.0, 99.5, 99.5, 99.5],
        [100.0, 100.0, 100.0, 100.0],
    )
    assert result.outcome_1_5 == "loss"
    assert result.outcome_2_0 == "loss"
    assert result.y_1_5 == 0.0
    assert result.y_2_0 == 0.0


def test_timeout_has_no_binary_label():
    result = _path(
        [100.4, 100.8, 100.3, 100.2],
        [99.5, 99.6, 99.5, 99.7],
        [100.1, 100.4, 100.2, 100.15],
    )
    assert result.outcome_1_5 == "timeout"
    assert result.y_1_5 is None
    assert result.reached_2r == 0.0
    assert result.bars_to_outcome == 4
    assert result.horizon_close == pytest.approx(100.15)
    assert result.mfe_r == pytest.approx(0.8)


def test_incomplete_horizon_stays_open_even_if_stop_was_touched():
    result = _path([100.2, 100.0], [98.0, 99.0], [99.0, 99.5], horizon=4)
    assert result.outcome_1_5 == "open"
    assert result.y_1_5 is None


def test_gap_through_stop_is_a_loss():
    result = _path(
        [100.0, 100.0, 100.0, 100.0],
        [98.0, 99.0, 99.0, 99.0],
        [99.0, 99.0, 99.0, 99.0],
        entry=99.0,
        sl=99.5,
    )
    assert result.outcome_1_5 == "loss"
    assert result.y_1_5 == 0.0
    assert result.bars_to_outcome == 1


def test_bars_before_entry_do_not_decide_the_label():
    result = _path(
        [1000.0, 1000.0, 100.2, 100.3],
        [90.0, 90.0, 99.5, 99.6],
        [100.0, 100.0, 100.1, 100.2],
        entry_index=2,
        horizon=2,
    )
    assert result.outcome_1_5 == "timeout"
    assert result.y_1_5 is None
