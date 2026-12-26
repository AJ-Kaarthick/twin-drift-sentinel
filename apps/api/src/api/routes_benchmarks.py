"""Benchmark summary and async background benchmark execution endpoints."""

from __future__ import annotations

import json
import sys
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Request

from src.config import REPO_ROOT, Settings
from src.runtime.store import SentinelStore
from src.schemas.benchmarks import (
    BenchmarkRunRequest,
    BenchmarkRunStatusResponse,
    BenchmarkSummaryResponse,
)

router = APIRouter(tags=["benchmarks"])

DEFAULT_LATEST_JSON = REPO_ROOT / "benchmarks" / "results" / "latest.json"
RUNTIME_BENCHMARK_JSON = REPO_ROOT / "data" / "runtime_benchmark.json"


class BenchmarkJobManager:
    """Coordinates a single non-blocking background benchmark run."""

    def __init__(self, settings: Settings, store: SentinelStore) -> None:
        self._settings = settings
        self._store = store
        self._lock = threading.Lock()
        self._status: Literal["idle", "running", "completed", "failed"] = "idle"
        self._job_id: str | None = None
        self._started_at: str | None = None
        self._finished_at: str | None = None
        self._error: str | None = None
        self._thread: threading.Thread | None = None

    def get_status(self) -> BenchmarkRunStatusResponse:
        with self._lock:
            return BenchmarkRunStatusResponse(
                status=self._status,
                job_id=self._job_id,
                started_at=self._started_at,
                finished_at=self._finished_at,
                error=self._error,
            )

    def start_job(self, req: BenchmarkRunRequest) -> BenchmarkRunStatusResponse:
        with self._lock:
            if self._status == "running":
                raise RuntimeError("A benchmark job is already running.")
            now = datetime.now(UTC)
            job_id = f"job-{now.strftime('%Y%m%dT%H%M%SZ')}"
            self._status = "running"
            self._job_id = job_id
            self._started_at = now.isoformat()
            self._finished_at = None
            self._error = None

            self._thread = threading.Thread(
                target=self._run_worker,
                args=(req.max_stream_rows, req.drift_tick),
                name=f"benchmark-{job_id}",
                daemon=True,
            )
            self._thread.start()
            return BenchmarkRunStatusResponse(
                status=self._status,
                job_id=self._job_id,
                started_at=self._started_at,
                finished_at=None,
                error=None,
            )

    def _run_worker(self, max_stream_rows: int | None, drift_tick: int) -> None:
        try:
            if str(REPO_ROOT) not in sys.path:
                sys.path.insert(0, str(REPO_ROOT))
            from benchmarks.run_benchmarks import run_benchmark_suite

            run_benchmark_suite(
                data_path=self._settings.dataset_path,
                output_path=RUNTIME_BENCHMARK_JSON,
                warmup_rows=self._settings.warmup_rows,
                batch_size=self._settings.batch_size,
                drift_tick=drift_tick,
                max_stream_rows=max_stream_rows,
                persist_db=True,
                db_path=self._settings.db_path,
                workers=1,
            )
            with self._lock:
                self._status = "completed"
                self._finished_at = datetime.now(UTC).isoformat()
        except Exception as exc:
            with self._lock:
                self._status = "failed"
                self._finished_at = datetime.now(UTC).isoformat()
                self._error = str(exc)


@router.get("/benchmarks/summary", response_model=BenchmarkSummaryResponse)
def get_benchmark_summary(request: Request) -> BenchmarkSummaryResponse:
    """Return latest benchmark results from SQLite, falling back to latest.json."""
    store: SentinelStore = request.app.state.store
    latest = store.get_latest_benchmark()
    if latest is not None and isinstance(latest.get("results"), dict):
        return BenchmarkSummaryResponse(**latest["results"])

    results_path: Path = getattr(request.app.state, "benchmark_results_path", DEFAULT_LATEST_JSON)
    if results_path.is_file():
        payload = json.loads(results_path.read_text(encoding="utf-8"))
        return BenchmarkSummaryResponse(**payload)

    raise HTTPException(
        status_code=404,
        detail="No benchmark results available. Run 'make benchmark' or POST /benchmarks/run.",
    )


@router.post("/benchmarks/run", response_model=BenchmarkRunStatusResponse)
def run_benchmarks(payload: BenchmarkRunRequest, request: Request) -> BenchmarkRunStatusResponse:
    """Start a non-blocking background benchmark job (409 if one is already running)."""
    manager: BenchmarkJobManager = request.app.state.benchmark_manager
    try:
        return manager.start_job(payload)
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/benchmarks/status", response_model=BenchmarkRunStatusResponse)
def get_benchmark_status(request: Request) -> BenchmarkRunStatusResponse:
    """Return current status of the background benchmark runner."""
    manager: BenchmarkJobManager = request.app.state.benchmark_manager
    return manager.get_status()
