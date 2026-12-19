"""Manual labels live here. Automatic outcomes are written once and then left alone."""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path

LABELS = ("Good", "Bad", "Review", "Skip")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS pattern_label (
  symbol TEXT NOT NULL,
  timeframe TEXT NOT NULL,
  signal_ts INTEGER NOT NULL,
  signal_index INTEGER,
  entry_ts INTEGER,
  source TEXT NOT NULL,
  preliminary_label TEXT,
  manual_label TEXT,
  preliminary_at INTEGER,
  final_at INTEGER,
  revealed INTEGER NOT NULL DEFAULT 0,
  automatic_outcome_1_5 TEXT,
  automatic_outcome_2_0 TEXT,
  mfe_r REAL,
  mae_r REAL,
  y_1_5 REAL,
  y_2_0 REAL,
  reached_2r REAL,
  entry_price REAL,
  sl_price REAL,
  tp_1_5 REAL,
  tp_2_0 REAL,
  features_json TEXT,
  context_json TEXT,
  PRIMARY KEY (symbol, timeframe, signal_ts)
);

CREATE TABLE IF NOT EXISTS lab_state (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  symbol TEXT,
  timeframe TEXT,
  signal_ts INTEGER,
  filter_name TEXT
);
"""


class LabelStore:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def get(self, symbol: str, timeframe: str, signal_ts: int) -> dict | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM pattern_label
                WHERE symbol = ? AND timeframe = ? AND signal_ts = ?
                """,
                (symbol, timeframe, int(signal_ts)),
            ).fetchone()
        return dict(row) if row else None

    def list_symbol(self, symbol: str, timeframe: str) -> dict[int, dict]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM pattern_label
                WHERE symbol = ? AND timeframe = ?
                """,
                (symbol, timeframe),
            ).fetchall()
        return {int(row["signal_ts"]): dict(row) for row in rows}

    def save_preliminary(self, snapshot: dict) -> dict:
        """Insert the frozen automatic outcome, or update only the preliminary label."""
        label = snapshot["preliminary_label"]
        if label not in LABELS:
            raise ValueError(f"unknown label: {label}")
        key = (snapshot["symbol"], snapshot["timeframe"], int(snapshot["signal_ts"]))
        now = int(time.time())
        with self._connect() as conn:
            existing = conn.execute(
                """
                SELECT automatic_outcome_1_5, automatic_outcome_2_0, mfe_r, mae_r
                FROM pattern_label
                WHERE symbol = ? AND timeframe = ? AND signal_ts = ?
                """,
                key,
            ).fetchone()
            if existing is None:
                conn.execute(
                    """
                    INSERT INTO pattern_label (
                      symbol, timeframe, signal_ts, signal_index, entry_ts, source,
                      preliminary_label, preliminary_at, revealed,
                      automatic_outcome_1_5, automatic_outcome_2_0, mfe_r, mae_r,
                      y_1_5, y_2_0, reached_2r, entry_price, sl_price, tp_1_5, tp_2_0,
                      features_json, context_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        snapshot["symbol"],
                        snapshot["timeframe"],
                        int(snapshot["signal_ts"]),
                        snapshot.get("signal_index"),
                        snapshot.get("entry_ts"),
                        snapshot["source"],
                        label,
                        now,
                        snapshot.get("automatic_outcome_1_5"),
                        snapshot.get("automatic_outcome_2_0"),
                        snapshot.get("mfe_r"),
                        snapshot.get("mae_r"),
                        snapshot.get("y_1_5"),
                        snapshot.get("y_2_0"),
                        snapshot.get("reached_2r"),
                        snapshot.get("entry_price"),
                        snapshot.get("sl_price"),
                        snapshot.get("tp_1_5"),
                        snapshot.get("tp_2_0"),
                        snapshot.get("features_json"),
                        snapshot.get("context_json"),
                    ),
                )
            else:
                conn.execute(
                    """
                    UPDATE pattern_label
                    SET preliminary_label = ?, preliminary_at = ?
                    WHERE symbol = ? AND timeframe = ? AND signal_ts = ?
                    """,
                    (label, now, *key),
                )
        saved = self.get(*key)
        assert saved is not None
        return saved

    def mark_revealed(self, symbol: str, timeframe: str, signal_ts: int) -> dict:
        key = (symbol, timeframe, int(signal_ts))
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT preliminary_label FROM pattern_label
                WHERE symbol = ? AND timeframe = ? AND signal_ts = ?
                """,
                key,
            ).fetchone()
            if row is None or not row["preliminary_label"]:
                raise PermissionError("preliminary label is required before the future is shown")
            conn.execute(
                """
                UPDATE pattern_label SET revealed = 1
                WHERE symbol = ? AND timeframe = ? AND signal_ts = ?
                """,
                key,
            )
        saved = self.get(*key)
        assert saved is not None
        return saved

    def save_final(self, symbol: str, timeframe: str, signal_ts: int, label: str) -> dict:
        if label not in LABELS:
            raise ValueError(f"unknown label: {label}")
        key = (symbol, timeframe, int(signal_ts))
        now = int(time.time())
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT preliminary_label, revealed, automatic_outcome_1_5, automatic_outcome_2_0
                FROM pattern_label
                WHERE symbol = ? AND timeframe = ? AND signal_ts = ?
                """,
                key,
            ).fetchone()
            if row is None or not row["preliminary_label"]:
                raise PermissionError("save a preliminary label first")
            if label != "Skip" and not row["revealed"]:
                raise PermissionError("open the next 40 candles before the final label")
            before_15 = row["automatic_outcome_1_5"]
            before_2 = row["automatic_outcome_2_0"]
            conn.execute(
                """
                UPDATE pattern_label
                SET manual_label = ?, final_at = ?
                WHERE symbol = ? AND timeframe = ? AND signal_ts = ?
                """,
                (label, now, *key),
            )
        saved = self.get(*key)
        assert saved is not None
        if saved["automatic_outcome_1_5"] != before_15 or saved["automatic_outcome_2_0"] != before_2:
            raise RuntimeError("final label changed the automatic outcome")
        return saved

    def get_state(self) -> dict | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM lab_state WHERE id = 1").fetchone()
        if row is None or row["symbol"] is None:
            return None
        return dict(row)

    def set_state(self, symbol: str, timeframe: str, signal_ts: int | None, filter_name: str) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO lab_state (id, symbol, timeframe, signal_ts, filter_name)
                VALUES (1, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                  symbol = excluded.symbol,
                  timeframe = excluded.timeframe,
                  signal_ts = excluded.signal_ts,
                  filter_name = excluded.filter_name
                """,
                (symbol, timeframe, None if signal_ts is None else int(signal_ts), filter_name),
            )
