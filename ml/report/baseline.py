"""Expectancy of every sharp RSI cross, gross and after costs."""

from __future__ import annotations

import math

import pandas as pd

from ml import config

_LABELED = ("win", "loss", "timeout")


def r_multiple(
    outcome: str,
    entry: float,
    risk: float,
    horizon_close: float,
    target: float,
    net: bool,
) -> float | None:
    if outcome == "win":
        r = float(target)
    elif outcome == "loss":
        r = -1.0
    elif outcome == "timeout":
        if not _positive(entry) or not _positive(risk) or not _finite(horizon_close):
            return None
        r = (float(horizon_close) - float(entry)) / float(risk)
    else:
        return None
    if net and _positive(entry) and _positive(risk):
        r -= float(entry) * (2.0 * config.COST_BPS_PER_SIDE / 10_000.0) / float(risk)
    return r


def _finite(value) -> bool:
    try:
        return value is not None and math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def _positive(value) -> bool:
    return _finite(value) and float(value) > 0


def _empty_metrics() -> dict:
    return {
        "n": 0,
        "wins_1_5": 0,
        "losses_1_5": 0,
        "timeouts_1_5": 0,
        "wins_2_0": 0,
        "losses_2_0": 0,
        "timeouts_2_0": 0,
        "win_rate_1_5": None,
        "win_rate_2_0": None,
        "timeout_rate": None,
        "expectancy_gross_1_5": None,
        "expectancy_net_1_5": None,
        "expectancy_gross_2_0": None,
        "expectancy_net_2_0": None,
        "profit_factor_gross": None,
        "profit_factor_net": None,
        "max_drawdown_net": None,
    }


def _profit_factor(values: list[float]) -> float | None:
    gains = sum(value for value in values if value > 0)
    losses = sum(-value for value in values if value < 0)
    if losses == 0:
        return math.inf if gains > 0 else None
    return gains / losses


def _mean(values: list[float]) -> float | None:
    if not values:
        return None
    return sum(values) / len(values)


def _drawdown(values: list[float]) -> float | None:
    if not values:
        return None
    equity = 0.0
    peak = 0.0
    worst = 0.0
    for value in values:
        equity += value
        peak = max(peak, equity)
        worst = min(worst, equity - peak)
    return worst


def _rs(frame: pd.DataFrame, outcome_col: str, target: float, net: bool) -> list[float]:
    work = frame.sort_values("signal_ts") if "signal_ts" in frame.columns else frame
    values = []
    for row in work.itertuples(index=False):
        r = r_multiple(
            getattr(row, outcome_col),
            getattr(row, "entry_price"),
            getattr(row, "risk_distance"),
            getattr(row, "horizon_close"),
            target,
            net,
        )
        if r is not None:
            values.append(r)
    return values


def _rate(numerator: int, denominator: int) -> float | None:
    if denominator <= 0:
        return None
    return numerator / denominator


def summarize(frame: pd.DataFrame | None) -> dict:
    if frame is None or len(frame) == 0 or "outcome_1_5" not in frame.columns:
        return _empty_metrics()
    work = frame[frame["outcome_1_5"].isin(_LABELED)].copy()
    if work.empty:
        return _empty_metrics()

    wins = int((work["outcome_1_5"] == "win").sum())
    losses = int((work["outcome_1_5"] == "loss").sum())
    timeouts = int((work["outcome_1_5"] == "timeout").sum())
    wins_2 = int((work["outcome_2_0"] == "win").sum())
    losses_2 = int((work["outcome_2_0"] == "loss").sum())
    timeouts_2 = int((work["outcome_2_0"] == "timeout").sum())
    gross = _rs(work, "outcome_1_5", config.TARGET_PRIMARY, net=False)
    net = _rs(work, "outcome_1_5", config.TARGET_PRIMARY, net=True)
    gross_2 = _rs(work, "outcome_2_0", config.TARGET_SECONDARY, net=False)
    net_2 = _rs(work, "outcome_2_0", config.TARGET_SECONDARY, net=True)
    return {
        "n": int(len(work)),
        "wins_1_5": wins,
        "losses_1_5": losses,
        "timeouts_1_5": timeouts,
        "wins_2_0": wins_2,
        "losses_2_0": losses_2,
        "timeouts_2_0": timeouts_2,
        "win_rate_1_5": _rate(wins, wins + losses),
        "win_rate_2_0": _rate(wins_2, wins_2 + losses_2),
        "timeout_rate": _rate(timeouts, int(len(work))),
        "expectancy_gross_1_5": _mean(gross),
        "expectancy_net_1_5": _mean(net),
        "expectancy_gross_2_0": _mean(gross_2),
        "expectancy_net_2_0": _mean(net_2),
        "profit_factor_gross": _profit_factor(gross),
        "profit_factor_net": _profit_factor(net),
        "max_drawdown_net": _drawdown(net),
    }


def full_report(frame: pd.DataFrame | None) -> dict:
    if frame is None or len(frame) == 0 or "outcome_1_5" not in frame.columns:
        frame = pd.DataFrame(columns=["outcome_1_5", "overlapped", "cluster_keep", "timeframe", "symbol", "regime"])
    labeled = frame[frame["outcome_1_5"].isin(_LABELED)]
    primary = labeled[labeled["cluster_keep"] == 1] if "cluster_keep" in labeled.columns else labeled
    by_symbol = {}
    by_regime = {}
    if len(primary):
        for symbol, group in primary.groupby("symbol", sort=True):
            by_symbol[str(symbol)] = summarize(group)
        for regime, group in primary.groupby("regime", sort=True):
            by_regime[str(regime)] = summarize(group)
    return {
        "parameters": config.parameters(),
        "counts": {
            "candidates": int(len(frame)),
            "overlapped": int(frame["overlapped"].sum()) if "overlapped" in frame.columns and len(frame) else 0,
            "overlapped_rate": (
                float(frame["overlapped"].mean()) if "overlapped" in frame.columns and len(frame) else None
            ),
            "open": int((frame["outcome_1_5"] == "open").sum()) if len(frame) else 0,
            "invalid": int((frame["outcome_1_5"] == "invalid").sum()) if len(frame) else 0,
            "labeled": int(len(labeled)),
        },
        "all_labeled": summarize(labeled),
        "cluster_first": summarize(primary),
        "by_timeframe": {
            timeframe: summarize(primary[primary["timeframe"] == timeframe] if len(primary) else primary)
            for timeframe in ("1h", "4h")
        },
        "by_symbol": by_symbol,
        "by_regime": by_regime,
    }


def _num(value, digits: int = 3) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, float) and math.isinf(value):
        return "inf"
    return f"{float(value):.{digits}f}"


def _pct(value) -> str:
    if value is None:
        return "n/a"
    return f"{float(value) * 100:.1f}%"


def _block(title: str, metrics: dict) -> list[str]:
    if not metrics or metrics["n"] == 0:
        return [f"{title}: нет сделок"]
    return [
        (
            f"{title}: n={metrics['n']} "
            f"win={metrics['wins_1_5']} loss={metrics['losses_1_5']} timeout={metrics['timeouts_1_5']}"
        ),
        (
            f"  win 1.5R={_pct(metrics['win_rate_1_5'])} "
            f"win 2R={_pct(metrics['win_rate_2_0'])} "
            f"timeout={_pct(metrics['timeout_rate'])}"
        ),
        (
            f"  E_gross={_num(metrics['expectancy_gross_1_5'])} "
            f"E_net={_num(metrics['expectancy_net_1_5'])} "
            f"E2_gross={_num(metrics['expectancy_gross_2_0'])} "
            f"E2_net={_num(metrics['expectancy_net_2_0'])}"
        ),
        (
            f"  PF_gross={_num(metrics['profit_factor_gross'])} "
            f"PF_net={_num(metrics['profit_factor_net'])} "
            f"DD_net={_num(metrics['max_drawdown_net'])}"
        ),
    ]


def format_report(report: dict) -> str:
    counts = report["counts"]
    lines = [
        "Базовый сценарий: резкий RSI(6) вниз через 20",
        f"Признаки: {config.FEATURE_SET_VERSION}  горизонт: {config.HORIZON}  "
        f"издержки: {config.COST_BPS_PER_SIDE:.0f} bps на сторону",
        (
            f"Кандидаты: {counts['candidates']}  размеченные: {counts['labeled']}  "
            f"незакрытые: {counts['open']}  невалидные: {counts['invalid']}"
        ),
        (
            f"Перекрытые: {counts['overlapped']} ({_pct(counts['overlapped_rate'])})"
        ),
        "",
        *_block("Все резкие пересечения", report["all_labeled"]),
        "",
        *_block("Первый сигнал кластера", report["cluster_first"]),
        "",
        "По таймфреймам (первый сигнал кластера)",
    ]
    for timeframe in ("1h", "4h"):
        lines.extend(_block(timeframe, report["by_timeframe"][timeframe]))
    lines.append("")
    lines.append("По символам (первый сигнал кластера)")
    if not report["by_symbol"]:
        lines.append("нет сделок")
    for symbol, metrics in report["by_symbol"].items():
        lines.extend(_block(symbol, metrics))
    lines.append("")
    lines.append("По режиму ADX (первый сигнал кластера)")
    if not report["by_regime"]:
        lines.append("нет сделок")
    for regime, metrics in report["by_regime"].items():
        lines.extend(_block(regime, metrics))
    return "\n".join(lines)
