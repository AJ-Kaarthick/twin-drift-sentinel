"""Integration tests for FastAPI REST endpoints, SSE streaming, triage, and reset."""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from src.config import Settings
from src.main import create_app


def _make_stream_parquet(path: Path, rows: int = 800) -> Path:
    rng = np.random.default_rng(42)
    labels = (rng.random(rows) < 0.15).astype(np.int64)
    df = pd.DataFrame(
        {
            "stime": 1_421_927_000.0 + np.arange(rows, dtype=np.float64),
            "proto": rng.choice(["tcp", "udp", "icmp"], size=rows),
            "service": rng.choice(["-", "http", "dns"], size=rows),
            "state": rng.choice(["FIN", "CON", "INT"], size=rows),
            "dur": rng.uniform(0.01, 2.0, size=rows),
            "sbytes": np.where(
                labels == 1,
                rng.integers(20000, 90000, size=rows),
                rng.integers(100, 1500, size=rows),
            ),
            "dbytes": rng.integers(50, 2000, size=rows),
            "rate": rng.uniform(5.0, 200.0, size=rows),
            "sttl": rng.choice([31, 62, 254], size=rows),
            "dttl": rng.choice([29, 60, 252], size=rows),
            "sload": rng.uniform(200.0, 15000.0, size=rows),
            "dload": rng.uniform(100.0, 10000.0, size=rows),
            "spkts": rng.integers(1, 50, size=rows),
            "dpkts": rng.integers(0, 40, size=rows),
            "ct_state_ttl": rng.integers(0, 4, size=rows),
            "ct_srv_src": rng.integers(1, 10, size=rows),
            "ct_srv_dst": rng.integers(1, 10, size=rows),
            "attack_cat": np.where(labels == 1, "Exploits", "Normal"),
            "label": labels,
        }
    )
    df.to_parquet(path, index=False)
    return path


def _sample_benchmark_payload() -> dict[str, Any]:
    return {
        "run_id": "bench-test-001",
        "created_at": "2026-12-26T12:00:00+00:00",
        "config": {"warmup_rows": 300, "batch_size": 50},
        "dataset_profile": {
            "dataset_rows": 800,
            "warmup_rows": 300,
            "stream_rows": 500,
            "stream_ticks": 10,
            "attack_ratio": 0.15,
            "attack_categories": {"Normal": 680, "Exploits": 120},
            "drift_injection_tick": 4,
        },
        "model_comparison": [
            {
                "model": "isolation_forest",
                "pr_auc": 0.80,
                "overall_fpr": 0.10,
                "post_drift_fpr": 0.25,
                "precision": 0.70,
                "recall": 0.85,
                "f1": 0.77,
                "drift_detection_delay_ticks": None,
                "avg_tick_latency_ms": 10.0,
                "labels_used": 0,
            }
        ],
        "drift_comparison": [
            {
                "scenario": "load_surge",
                "detector": "adwin",
                "drift_detection_delay_ticks": 5,
                "false_drift_alarms_pre_injection": 0,
                "post_drift_fpr": 0.12,
            }
        ],
        "budget_ablation": [
            {
                "budget_pct": 1.0,
                "strategy": "uncertainty",
                "labels_used": 5,
                "pr_auc": 0.85,
                "overall_fpr": 0.05,
                "post_drift_fpr": 0.08,
                "f1": 0.82,
            }
        ],
        "fpr_trajectory": [{"tick": 1, "isolation_forest": 0.08}],
    }


def _make_settings(tmp_path: Path, budget_ratio: float = 0.02) -> Settings:
    parquet = _make_stream_parquet(tmp_path / "stream.parquet", rows=800)
    return Settings(
        dataset_path=parquet,
        db_path=tmp_path / "api_test.db",
        warmup_rows=300,
        batch_size=50,
        label_budget_ratio=budget_ratio,
        dbscan_window_size=200,
    )


def test_stream_lifecycle_triage_reset_and_benchmarks(tmp_path: Path) -> None:
    cfg = _make_settings(tmp_path, budget_ratio=0.02)
    bench_json = tmp_path / "latest.json"
    bench_payload = _sample_benchmark_payload()
    bench_json.write_text(json.dumps(bench_payload), encoding="utf-8")

    app = create_app(cfg, benchmark_results_path=bench_json)
    with TestClient(app) as client:
        # 1. Snapshot hydration shape including 12x12 u_matrix.
        snap_res = client.get("/api/v1/state/snapshot")
        assert snap_res.status_code == 200
        snap = snap_res.json()
        assert snap["engine_state"] == "idle"
        assert snap["current_tick"] == 0
        assert snap["total_ticks"] == 10
        assert len(snap["u_matrix"]) == 12
        assert len(snap["u_matrix"][0]) == 12

        # Persist a benchmark run to verify reset keeps it intact.
        app.state.store.save_benchmark_run(
            run_id=bench_payload["run_id"],
            config=bench_payload["config"],
            results=bench_payload,
            created_at=bench_payload["created_at"],
        )

        # 2. Inject drift and start stream replay.
        inj_res = client.post(
            "/api/v1/stream/inject-drift",
            json={"mode": "load_surge", "magnitude": 2.5, "duration_ticks": 5},
        )
        assert inj_res.status_code == 200
        assert inj_res.json()["status"] == "scheduled"

        start_res = client.post("/api/v1/stream/start", json={"speed_ms": 100})
        assert start_res.status_code == 200
        assert start_res.json()["engine_state"] == "running"

        # /health must remain immediately responsive while worker runs.
        health_res = client.get("/api/v1/health")
        assert health_res.status_code == 200
        assert health_res.json()["dataset_ready"] is True

        # Wait until at least 3 ticks have elapsed.
        deadline = time.monotonic() + 5.0
        cur_tick = 0
        while time.monotonic() < deadline:
            cur_tick = client.get("/api/v1/state/snapshot").json()["current_tick"]
            if cur_tick >= 3:
                break
            time.sleep(0.05)

        pause_res = client.post("/api/v1/stream/pause")
        assert pause_res.status_code == 200
        assert pause_res.json()["current_tick"] >= 3
        assert pause_res.json()["engine_state"] in ("paused", "completed")

        # 3. Triage queue and verdict submission (plus 404 for unknown ID).
        missing_res = client.post("/api/v1/triage/does-not-exist/label", json={"label": "attack"})
        assert missing_res.status_code == 404

        queue_res = client.get("/api/v1/triage/queue")
        assert queue_res.status_code == 200
        queue = queue_res.json()
        assert len(queue["pending"]) >= 1

        target_id = queue["pending"][0]["id"]
        label_res = client.post(f"/api/v1/triage/{target_id}/label", json={"label": "normal"})
        assert label_res.status_code == 200
        label_data = label_res.json()
        assert label_data["item_id"] == target_id
        assert label_data["labeled_count"] == 1

        # Verify persisted in SQLite.
        persisted = app.state.store.list_triage_labels()
        assert len(persisted) == 1
        assert persisted[0]["id"] == target_id

        # 4. Benchmarks summary & status endpoints.
        b_res = client.get("/api/v1/benchmarks/summary")
        assert b_res.status_code == 200
        assert b_res.json()["run_id"] == "bench-test-001"
        assert client.get("/api/v1/benchmarks/status").json()["status"] == "idle"

        # 5. Reset clears ticks and session labels while keeping benchmark history.
        reset_res = client.post("/api/v1/stream/reset")
        assert reset_res.status_code == 200
        assert reset_res.json()["engine_state"] == "idle"
        assert reset_res.json()["current_tick"] == 0
        assert app.state.store.list_triage_labels() == []
        assert app.state.store.get_latest_benchmark() is not None


@pytest.mark.asyncio
async def test_sse_stream_emits_snapshot_and_live_tick(tmp_path: Path) -> None:
    cfg = _make_settings(tmp_path, budget_ratio=0.02)
    app = create_app(cfg)

    class _FakeRequest:
        def __init__(self, target_app: Any) -> None:
            self.app = target_app

        async def is_disconnected(self) -> bool:
            return False

    from src.api.routes_stream import stream_events

    async with app.router.lifespan_context(app):
        response = await stream_events(_FakeRequest(app))  # type: ignore[arg-type]
        body_iter = response.body_iterator

        # First frame must be an immediate snapshot.
        first_chunk = await asyncio.wait_for(body_iter.__anext__(), timeout=2.0)  # type: ignore[union-attr]
        first_text = first_chunk if isinstance(first_chunk, str) else first_chunk.decode("utf-8")
        assert first_text.startswith("event: snapshot\n")
        assert "u_matrix" in first_text

        # Start streaming and verify at least one live tick frame arrives.
        app.state.worker.start(speed_ms=100)
        seen_tick = False
        for _ in range(5):
            chunk = await asyncio.wait_for(body_iter.__anext__(), timeout=3.0)  # type: ignore[union-attr]
            text = chunk if isinstance(chunk, str) else chunk.decode("utf-8")
            if text.startswith("event: tick\n"):
                payload_line = next(ln for ln in text.splitlines() if ln.startswith("data: "))
                payload = json.loads(payload_line[6:])
                assert payload["tick"] >= 1
                assert len(payload["u_matrix"]) == 12
                seen_tick = True
                break

        app.state.worker.pause()
        await body_iter.aclose()  # type: ignore[union-attr]
        assert seen_tick is True


@pytest.mark.asyncio
async def test_replay_worker_error_and_completion_broadcasts(tmp_path: Path) -> None:
    from src.runtime.replay_worker import ReplayWorker
    from src.runtime.store import SentinelStore

    parquet = _make_stream_parquet(tmp_path / "tiny_stream.parquet", rows=400)
    cfg = Settings(
        dataset_path=parquet,
        db_path=tmp_path / "worker_test.db",
        warmup_rows=300,
        batch_size=50,
        label_budget_ratio=0.02,
        dbscan_window_size=150,
    )
    store = SentinelStore(cfg.db_path)
    store.init_db()
    worker = ReplayWorker(cfg, store)
    worker.initialize()
    loop = asyncio.get_running_loop()
    queue = worker.subscribe(loop)

    try:
        # 1. Stream has only 2 ticks (100 rows / 50); verify completion snapshot broadcasts.
        worker.start(speed_ms=50)
        seen_completed = False
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            try:
                item = await asyncio.wait_for(queue.get(), timeout=0.5)
            except TimeoutError:
                continue
            if item is None:
                break
            ev_name, ev_data = item
            if ev_name == "snapshot" and ev_data.get("engine_state") == "completed":
                seen_completed = True
                break
        assert seen_completed is True

        # 2. Pause atomicity: after pause(), ticks must not advance.
        worker.reset()
        worker.start(speed_ms=50)
        paused_snap = worker.pause()
        tick_at_pause = paused_snap.current_tick
        time.sleep(0.2)
        assert worker.get_snapshot().current_tick == tick_at_pause

        # 3. Runtime error transitions engine_state to 'error' and broadcasts snapshot.
        worker.reset()

        def _boom() -> Any:
            raise RuntimeError("Injected tick failure")

        assert worker._engine is not None
        worker._engine.step_batch = _boom  # type: ignore[method-assign]
        worker.start(speed_ms=50)

        seen_error = False
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            try:
                item = await asyncio.wait_for(queue.get(), timeout=0.5)
            except TimeoutError:
                continue
            if item is None:
                break
            ev_name, ev_data = item
            if ev_name == "snapshot" and ev_data.get("engine_state") == "error":
                assert "Injected tick failure" in str(ev_data.get("last_error"))
                seen_error = True
                break
        assert seen_error is True
    finally:
        worker.unsubscribe(queue)
        worker.shutdown()
