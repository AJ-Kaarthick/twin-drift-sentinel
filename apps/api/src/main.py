"""FastAPI entrypoint for Twin-Drift Sentinel."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import pyarrow.parquet as pq
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from src.api.routes_benchmarks import (
    DEFAULT_LATEST_JSON,
    BenchmarkJobManager,
)
from src.api.routes_benchmarks import router as benchmarks_router
from src.api.routes_stream import router as stream_router
from src.api.routes_triage import router as triage_router
from src.config import Settings, settings
from src.runtime.replay_worker import ReplayWorker
from src.runtime.store import SentinelStore


class HealthResponse(BaseModel):
    """Health check response payload."""

    status: str
    dataset_ready: bool
    dataset_rows: int
    db_ready: bool


def _inspect_dataset(dataset_path: Path) -> tuple[bool, int]:
    if not dataset_path.is_file():
        return False, 0
    try:
        metadata = pq.read_metadata(dataset_path)
        return True, int(metadata.num_rows)
    except Exception:
        return False, 0


def create_app(
    app_settings: Settings | None = None,
    *,
    benchmark_results_path: Path = DEFAULT_LATEST_JSON,
) -> FastAPI:
    """Application factory enabling isolated settings during testing."""
    cfg = app_settings or settings
    store = SentinelStore(cfg.db_path)
    worker = ReplayWorker(cfg, store)
    benchmark_manager = BenchmarkJobManager(cfg, store)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        store.init_db()
        worker.initialize()
        app.state.store = store
        app.state.settings = cfg
        app.state.worker = worker
        app.state.benchmark_manager = benchmark_manager
        app.state.benchmark_results_path = benchmark_results_path
        try:
            yield
        finally:
            worker.shutdown()

    application = FastAPI(
        title="Twin-Drift Sentinel API",
        version="0.1.0",
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.get("/api/v1/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        dataset_ready, dataset_rows = _inspect_dataset(cfg.dataset_path)
        db_ready = store.is_ready()
        return HealthResponse(
            status="ok" if db_ready else "degraded",
            dataset_ready=dataset_ready,
            dataset_rows=dataset_rows,
            db_ready=db_ready,
        )

    application.include_router(stream_router, prefix="/api/v1")
    application.include_router(triage_router, prefix="/api/v1")
    application.include_router(benchmarks_router, prefix="/api/v1")

    return application


app = create_app()
