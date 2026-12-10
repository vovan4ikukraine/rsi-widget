"""Download hourly history, label sharp RSI crosses, print the baseline."""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from datetime import datetime, timezone

import pandas as pd

from ml import config
from ml.data.candles import empty_candles
from ml.data.resample import resample_4h
from ml.data.yahoo import YahooClient, coverage_row, safe_symbol_name
from ml.dataset import build_symbol_datasets
from ml.report.baseline import format_report, full_report


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _iso(ts: int | None) -> str | None:
    if ts is None:
        return None
    return datetime.fromtimestamp(int(ts), tz=timezone.utc).isoformat()


def _jsonable(value):
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, float):
        if math.isfinite(value):
            return value
        return None
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return value


def load_history(symbols: list[str], refresh: bool) -> tuple[list[tuple[str, str, pd.DataFrame]], list[dict]]:
    config.RAW_DIR.mkdir(parents=True, exist_ok=True)
    config.PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    client = YahooClient()
    series: list[tuple[str, str, pd.DataFrame]] = []
    manifest: list[dict] = []

    for symbol in symbols:
        path = config.RAW_DIR / f"{safe_symbol_name(symbol)}_1h.parquet"
        error = None
        used_cache = path.exists() and not refresh
        if used_cache:
            hourly = pd.read_parquet(path)
            print(f"{symbol} 1h: cache {len(hourly)} bars")
        else:
            try:
                hourly, error = client.download_1h(symbol)
            except Exception as exc:
                hourly = empty_candles()
                error = str(exc)
            if len(hourly):
                hourly.to_parquet(path, index=False)
                print(f"{symbol} 1h: downloaded {len(hourly)} bars")
            else:
                print(f"{symbol} 1h: no data ({error})")
            time.sleep(0.4)

        row = coverage_row(symbol, "1h", hourly, error)
        row["first_iso"] = _iso(row["first_ts"])
        row["last_iso"] = _iso(row["last_ts"])
        manifest.append(row)
        if hourly.empty:
            empty_4h = coverage_row(symbol, "4h", empty_candles(), error or "no 1h bars")
            empty_4h["first_iso"] = None
            empty_4h["last_iso"] = None
            manifest.append(empty_4h)
            continue

        four_hour = resample_4h(hourly)
        four_hour.to_parquet(config.PROCESSED_DIR / f"{safe_symbol_name(symbol)}_4h.parquet", index=False)
        row_4h = coverage_row(symbol, "4h", four_hour, None)
        row_4h["first_iso"] = _iso(row_4h["first_ts"])
        row_4h["last_iso"] = _iso(row_4h["last_ts"])
        manifest.append(row_4h)
        print(f"{symbol} 4h: {len(four_hour)} bars")
        series.append((symbol, "1h", hourly))
        series.append((symbol, "4h", four_hour))
    return series, manifest


def run(symbols: list[str] | None = None, refresh: bool = False) -> int:
    _configure_stdio()
    chosen = list(symbols or config.SYMBOLS)
    series, manifest_rows = load_history(chosen, refresh=refresh)
    dataset = build_symbol_datasets(series)
    config.PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    manifest = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "parameters": config.parameters(),
        "series": manifest_rows,
    }
    (config.PROCESSED_DIR / "manifest.json").write_text(
        json.dumps(manifest, indent=2),
        encoding="utf-8",
    )
    if len(dataset):
        dataset.to_parquet(config.PROCESSED_DIR / "dataset_v1.parquet", index=False)
    report = full_report(dataset)
    text = format_report(report)
    (config.PROCESSED_DIR / "baseline_report.json").write_text(
        json.dumps(_jsonable(report), indent=2),
        encoding="utf-8",
    )
    print()
    print(text)
    print()
    print(f"Манифест: {config.PROCESSED_DIR / 'manifest.json'}")
    if len(dataset):
        print(f"Датасет:  {config.PROCESSED_DIR / 'dataset_v1.parquet'} ({len(dataset)} строк)")
    else:
        print("Датасет пуст: резких пересечений на загруженной истории нет.")
    return 0 if report["counts"]["labeled"] else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the RSI bounce dataset and baseline report.")
    parser.add_argument("--refresh", action="store_true", help="Download hourly candles again.")
    parser.add_argument("--symbols", nargs="*", help="Yahoo symbols. Defaults to the v1 universe.")
    args = parser.parse_args(argv)
    return run(symbols=args.symbols, refresh=args.refresh)


if __name__ == "__main__":
    raise SystemExit(main())
