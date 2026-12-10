"""Hourly Yahoo chart download. History is capped near two years by the source."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from http import cookiejar

import pandas as pd

from ml import config
from ml.data.candles import drop_forming_hour, empty_candles, normalize_candles

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
CHART = "https://query1.finance.yahoo.com/v8/finance/chart/"


def chart_error(payload: dict) -> str | None:
    err = (payload.get("chart") or {}).get("error")
    if not err:
        return None
    if isinstance(err, dict):
        return str(err.get("description") or err.get("code") or err)
    return str(err)


def _at(seq, index):
    if seq is None or index >= len(seq):
        return None
    return seq[index]


def parse_chart_payload(payload: dict) -> pd.DataFrame:
    result = (payload.get("chart") or {}).get("result") or []
    if not result:
        return empty_candles()
    block = result[0] or {}
    timestamps = block.get("timestamp") or []
    quote = ((block.get("indicators") or {}).get("quote") or [{}])[0] or {}
    rows = []
    for i, ts in enumerate(timestamps):
        if ts is None:
            continue
        rows.append(
            {
                "timestamp": ts,
                "open": _at(quote.get("open"), i),
                "high": _at(quote.get("high"), i),
                "low": _at(quote.get("low"), i),
                "close": _at(quote.get("close"), i),
                "volume": _at(quote.get("volume"), i),
            }
        )
    return normalize_candles(pd.DataFrame(rows)) if rows else empty_candles()


class YahooClient:
    def __init__(self) -> None:
        self._cookies = cookiejar.CookieJar()
        self._opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self._cookies))
        self.crumb: str | None = None

    def _read(self, url: str, attempts: int = 3) -> bytes:
        last: Exception | None = None
        for attempt in range(attempts):
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            try:
                with self._opener.open(request, timeout=45) as response:
                    return response.read()
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", "replace")[:300]
                last = RuntimeError(f"HTTP {exc.code}: {detail}")
                time.sleep(1.5 * (attempt + 1))
            except (urllib.error.URLError, TimeoutError) as exc:
                last = exc
                time.sleep(1.5 * (attempt + 1))
        assert last is not None
        raise last

    def ensure_crumb(self) -> str:
        if self.crumb:
            return self.crumb
        try:
            self._read("https://fc.yahoo.com")
        except Exception:
            pass
        raw = self._read("https://query1.finance.yahoo.com/v1/test/getcrumb").decode("utf-8", "replace")
        self.crumb = raw.strip().strip('"')
        return self.crumb

    def _chart(self, symbol: str, days: int, with_crumb: bool) -> dict:
        # period1 exactly 730 days back is rejected: the range must be inside the last 730 days.
        # range=730d is the longest hourly window this endpoint accepts.
        if days >= config.HISTORY_DAYS:
            query = {"interval": "1h", "range": "730d"}
        else:
            now = int(time.time())
            query = {
                "interval": "1h",
                "period1": str(now - days * 24 * 60 * 60),
                "period2": str(now),
            }
        if with_crumb:
            query["crumb"] = self.ensure_crumb()
        url = CHART + urllib.parse.quote(symbol, safe="") + "?" + urllib.parse.urlencode(query)
        return json.loads(self._read(url))

    def download_1h(self, symbol: str, days: int | None = None) -> tuple[pd.DataFrame, str | None]:
        days = config.HISTORY_DAYS if days is None else days
        errors: list[str] = []
        for with_crumb in (False, True):
            try:
                payload = self._chart(symbol, days, with_crumb=with_crumb)
            except Exception as exc:
                errors.append(str(exc))
                continue
            frame = parse_chart_payload(payload)
            if not frame.empty:
                return drop_forming_hour(frame, int(time.time())), None
            err = chart_error(payload)
            if err:
                errors.append(err)
        return empty_candles(), "; ".join(errors) or "empty chart"


def coverage_row(symbol: str, timeframe: str, frame: pd.DataFrame, error: str | None = None) -> dict:
    if frame is None or frame.empty:
        return {
            "symbol": symbol,
            "timeframe": timeframe,
            "bars": 0,
            "first_ts": None,
            "last_ts": None,
            "error": error,
        }
    first = int(frame["timestamp"].iloc[0])
    last = int(frame["timestamp"].iloc[-1])
    return {
        "symbol": symbol,
        "timeframe": timeframe,
        "bars": int(len(frame)),
        "first_ts": first,
        "last_ts": last,
        "error": error,
    }


def safe_symbol_name(symbol: str) -> str:
    return symbol.replace("^", "idx_").replace("=", "_").replace("/", "_")
