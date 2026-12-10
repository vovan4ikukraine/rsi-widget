import pandas as pd

from ml.data.candles import drop_forming_hour, normalize_candles
from ml.data.resample import resample_4h


def _bar(hour: int, open_: float, volume: float = 1.0) -> dict:
    return {
        "timestamp": hour * 3600,
        "open": open_,
        "high": open_ + 1.0,
        "low": open_ - 0.5,
        "close": open_ + 0.25,
        "volume": volume,
    }


def test_resample_aggregates_two_closed_buckets():
    frame = pd.DataFrame([_bar(hour, 100 + hour) for hour in range(8)])
    out = resample_4h(frame)
    assert len(out) == 2
    assert int(out.iloc[0]["timestamp"]) == 0
    assert out.iloc[0]["open"] == 100
    assert out.iloc[0]["high"] == 104
    assert out.iloc[0]["low"] == 99.5
    assert out.iloc[0]["close"] == 103.25
    assert out.iloc[0]["volume"] == 4
    assert int(out.iloc[1]["timestamp"]) == 4 * 3600
    assert out.iloc[1]["open"] == 104
    assert out.iloc[1]["volume"] == 4


def test_resample_does_not_invent_a_missing_hour():
    hours = [0, 1, 2, 3, 5, 6, 7]
    frame = pd.DataFrame([_bar(hour, 100 + hour) for hour in hours])
    out = resample_4h(frame)
    assert len(out) == 2
    assert out.iloc[1]["open"] == 105
    assert out.iloc[1]["volume"] == 3
    assert out.iloc[1]["high"] == 108
    assert out.iloc[1]["low"] == 104.5


def test_resample_drops_unclosed_tail_bucket():
    frame = pd.DataFrame([_bar(hour, 100 + hour) for hour in range(7)])
    out = resample_4h(frame)
    assert len(out) == 1
    assert int(out.iloc[0]["timestamp"]) == 0


def test_normalize_drops_inverted_bars_and_forming_hour():
    frame = pd.DataFrame(
        [
            _bar(0, 10),
            {"timestamp": 3600, "open": 10, "high": 9, "low": 11, "close": 10, "volume": 1},
            _bar(2, 12),
        ]
    )
    clean = normalize_candles(frame)
    assert list(clean["timestamp"]) == [0, 2 * 3600]
    closed = drop_forming_hour(clean, now_ts=3600)
    assert list(closed["timestamp"]) == [0]
