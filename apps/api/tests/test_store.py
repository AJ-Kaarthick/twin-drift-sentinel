"""Persistence tests for SentinelStore (SQLite WAL mode)."""

from __future__ import annotations

from pathlib import Path

from src.runtime.store import SentinelStore


def test_store_wal_mode_crud_and_reset_session(tmp_path: Path) -> None:
    db_path = tmp_path / "test_sentinel.db"
    store = SentinelStore(db_path)
    store.init_db()

    assert store.is_ready() is True
    assert store.get_journal_mode() == "wal"

    # Triage labels CRUD
    label_rec = store.record_triage_label(
        label_id="lbl-1",
        tick=12,
        flow_index=4520,
        label="normal",
        uncertainty=0.81,
        unsupervised_score=0.92,
        fpr_before=0.06,
        fpr_after=0.03,
    )
    assert label_rec["id"] == "lbl-1"
    labels = store.list_triage_labels()
    assert len(labels) == 1
    assert labels[0]["flow_index"] == 4520
    assert labels[0]["fpr_after"] == 0.03

    # Drift events CRUD
    event_rec = store.record_drift_event(
        tick=25,
        detector="adwin",
        metric_value=0.42,
        magnitude=0.18,
        adaptation_applied=True,
    )
    assert event_rec["id"] > 0
    events = store.list_drift_events()
    assert len(events) == 1
    assert events[0]["detector"] == "adwin"
    assert events[0]["adaptation_applied"] == 1

    # Benchmark runs CRUD
    store.save_benchmark_run(
        run_id="bench-001",
        config={"warmup_rows": 4000, "batch_size": 50},
        results={"f1": 0.91, "fpr": 0.02},
        created_at="2026-12-26T10:00:00+00:00",
    )
    store.save_benchmark_run(
        run_id="bench-002",
        config={"warmup_rows": 4000, "batch_size": 100},
        results={"f1": 0.93, "fpr": 0.015},
        created_at="2026-12-26T11:00:00+00:00",
    )
    latest = store.get_latest_benchmark()
    assert latest is not None
    assert latest["id"] == "bench-002"
    assert latest["results"]["f1"] == 0.93

    # Reset clears session tables while keeping benchmark history.
    store.reset_session()
    assert store.list_triage_labels() == []
    assert store.list_drift_events() == []
    retained = store.get_latest_benchmark()
    assert retained is not None
    assert retained["id"] == "bench-002"
