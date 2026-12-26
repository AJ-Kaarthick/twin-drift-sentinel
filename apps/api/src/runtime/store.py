"""SQLite persistence repository for triage labels, drift events, and benchmarks."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


class SentinelStore:
    """Thread-safe-per-call SQLite repository configured in WAL mode."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def init_db(self) -> None:
        """Create database tables if they do not exist and enable WAL mode."""
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS triage_labels (
                    id TEXT PRIMARY KEY,
                    tick INTEGER NOT NULL,
                    flow_index INTEGER NOT NULL,
                    label TEXT NOT NULL,
                    uncertainty REAL NOT NULL,
                    unsupervised_score REAL NOT NULL,
                    fpr_before REAL,
                    fpr_after REAL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS drift_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    tick INTEGER NOT NULL,
                    detector TEXT NOT NULL,
                    metric_value REAL NOT NULL,
                    magnitude REAL NOT NULL,
                    adaptation_applied INTEGER NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS benchmark_runs (
                    id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    config_json TEXT NOT NULL,
                    results_json TEXT NOT NULL
                );
                """
            )
            conn.commit()

    def get_journal_mode(self) -> str:
        """Return the active SQLite journal mode (expected: 'wal')."""
        with self._connect() as conn:
            row = conn.execute("PRAGMA journal_mode;").fetchone()
            return str(row[0]).lower() if row else ""

    def is_ready(self) -> bool:
        """Check whether the database is reachable and required tables exist."""
        required_tables = {"triage_labels", "drift_events", "benchmark_runs"}
        try:
            with self._connect() as conn:
                rows = conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table';"
                ).fetchall()
            present = {str(r["name"]) for r in rows}
            return required_tables.issubset(present)
        except sqlite3.Error:
            return False

    def record_triage_label(
        self,
        *,
        label_id: str,
        tick: int,
        flow_index: int,
        label: str,
        uncertainty: float,
        unsupervised_score: float,
        fpr_before: float | None = None,
        fpr_after: float | None = None,
        created_at: str | None = None,
    ) -> dict[str, Any]:
        """Insert or replace a human triage label decision."""
        timestamp = created_at or _utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO triage_labels (
                    id, tick, flow_index, label, uncertainty,
                    unsupervised_score, fpr_before, fpr_after, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    label_id,
                    tick,
                    flow_index,
                    label,
                    uncertainty,
                    unsupervised_score,
                    fpr_before,
                    fpr_after,
                    timestamp,
                ),
            )
            conn.commit()
        return {
            "id": label_id,
            "tick": tick,
            "flow_index": flow_index,
            "label": label,
            "uncertainty": uncertainty,
            "unsupervised_score": unsupervised_score,
            "fpr_before": fpr_before,
            "fpr_after": fpr_after,
            "created_at": timestamp,
        }

    def list_triage_labels(self) -> list[dict[str, Any]]:
        """Return all triage labels ordered by tick and flow_index."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, tick, flow_index, label, uncertainty,
                       unsupervised_score, fpr_before, fpr_after, created_at
                FROM triage_labels
                ORDER BY tick ASC, flow_index ASC;
                """
            ).fetchall()
        return [dict(row) for row in rows]

    def record_drift_event(
        self,
        *,
        tick: int,
        detector: str,
        metric_value: float,
        magnitude: float,
        adaptation_applied: bool | int,
        created_at: str | None = None,
    ) -> dict[str, Any]:
        """Record a detected drift event."""
        timestamp = created_at or _utc_now_iso()
        applied_int = int(bool(adaptation_applied))
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO drift_events (
                    tick, detector, metric_value, magnitude, adaptation_applied, created_at
                ) VALUES (?, ?, ?, ?, ?, ?);
                """,
                (tick, detector, metric_value, magnitude, applied_int, timestamp),
            )
            conn.commit()
            event_id = int(cursor.lastrowid or 0)
        return {
            "id": event_id,
            "tick": tick,
            "detector": detector,
            "metric_value": metric_value,
            "magnitude": magnitude,
            "adaptation_applied": applied_int,
            "created_at": timestamp,
        }

    def list_drift_events(self) -> list[dict[str, Any]]:
        """Return all drift events ordered chronologically by id."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, tick, detector, metric_value, magnitude, adaptation_applied, created_at
                FROM drift_events
                ORDER BY id ASC;
                """
            ).fetchall()
        return [dict(row) for row in rows]

    def save_benchmark_run(
        self,
        *,
        run_id: str,
        config: dict[str, Any],
        results: dict[str, Any],
        created_at: str | None = None,
    ) -> dict[str, Any]:
        """Persist a benchmark run configuration and result payload."""
        timestamp = created_at or _utc_now_iso()
        config_json = json.dumps(config)
        results_json = json.dumps(results)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO benchmark_runs (id, created_at, config_json, results_json)
                VALUES (?, ?, ?, ?);
                """,
                (run_id, timestamp, config_json, results_json),
            )
            conn.commit()
        return {
            "id": run_id,
            "created_at": timestamp,
            "config": config,
            "results": results,
        }

    def get_latest_benchmark(self) -> dict[str, Any] | None:
        """Return the most recently created benchmark run, or None if empty."""
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id, created_at, config_json, results_json
                FROM benchmark_runs
                ORDER BY created_at DESC, rowid DESC
                LIMIT 1;
                """
            ).fetchone()
        if row is None:
            return None
        return {
            "id": str(row["id"]),
            "created_at": str(row["created_at"]),
            "config": json.loads(str(row["config_json"])),
            "results": json.loads(str(row["results_json"])),
        }

    def reset_session(self) -> None:
        """Clear session-scoped tables while preserving benchmark history."""
        with self._connect() as conn:
            conn.execute("DELETE FROM triage_labels;")
            conn.execute("DELETE FROM drift_events;")
            conn.commit()
