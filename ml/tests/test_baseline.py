import math

import pandas as pd
import pytest

from ml.report.baseline import format_report, full_report, summarize


def _row(**overrides):
    base = {
        "symbol": "BTC-USD",
        "timeframe": "1h",
        "regime": "up",
        "signal_ts": 1,
        "cluster_keep": 1,
        "overlapped": 0,
        "outcome_1_5": "win",
        "outcome_2_0": "win",
        "entry_price": 100.0,
        "risk_distance": 1.0,
        "horizon_close": 101.0,
    }
    base.update(overrides)
    return base


def test_expectancy_subtracts_round_trip_cost_without_changing_labels():
    frame = pd.DataFrame(
        [
            _row(signal_ts=1, outcome_1_5="win", outcome_2_0="win"),
            _row(signal_ts=2, outcome_1_5="loss", outcome_2_0="loss", horizon_close=99.0),
            _row(signal_ts=3, outcome_1_5="open", outcome_2_0="open", cluster_keep=1),
        ]
    )
    metrics = summarize(frame)
    assert metrics["n"] == 2
    assert metrics["wins_1_5"] == 1
    assert metrics["losses_1_5"] == 1
    assert metrics["timeouts_1_5"] == 0
    assert metrics["win_rate_1_5"] == 0.5
    assert metrics["expectancy_gross_1_5"] == 0.25
    assert metrics["expectancy_net_1_5"] == pytest.approx(0.15)
    assert metrics["profit_factor_gross"] == 1.5
    assert metrics["profit_factor_net"] == pytest.approx(1.4 / 1.1)
    assert metrics["max_drawdown_net"] == pytest.approx(-1.1)


def test_timeout_is_marked_to_market_and_overlap_is_separated():
    frame = pd.DataFrame(
        [
            _row(signal_ts=1, outcome_1_5="timeout", outcome_2_0="timeout", horizon_close=100.5),
            _row(
                signal_ts=2,
                outcome_1_5="win",
                outcome_2_0="loss",
                overlapped=1,
                cluster_keep=0,
            ),
        ]
    )
    report = full_report(frame)
    assert report["counts"]["candidates"] == 2
    assert report["counts"]["labeled"] == 2
    assert report["counts"]["overlapped"] == 1
    assert report["all_labeled"]["n"] == 2
    assert report["cluster_first"]["n"] == 1
    assert report["cluster_first"]["timeout_rate"] == 1.0
    assert report["cluster_first"]["expectancy_gross_1_5"] == 0.5
    assert report["cluster_first"]["expectancy_net_1_5"] == pytest.approx(0.4)
    assert report["cluster_first"]["win_rate_1_5"] is None
    text = format_report(report)
    assert "E_net=" in text
    assert "1h" in text
    assert math.isclose(report["all_labeled"]["expectancy_gross_1_5"], (0.5 + 1.5) / 2)


def test_yahoo_parser_drops_null_prices():
    from ml.data.yahoo import parse_chart_payload

    payload = {
        "chart": {
            "result": [
                {
                    "timestamp": [0, 3600],
                    "indicators": {
                        "quote": [
                            {
                                "open": [10.0, 12.0],
                                "high": [11.0, None],
                                "low": [9.5, 11.0],
                                "close": [10.5, 12.5],
                                "volume": [10, 5],
                            }
                        ]
                    },
                }
            ],
            "error": None,
        }
    }
    frame = parse_chart_payload(payload)
    assert len(frame) == 1
    assert int(frame.iloc[0]["timestamp"]) == 0
    assert frame.iloc[0]["volume"] == 10
