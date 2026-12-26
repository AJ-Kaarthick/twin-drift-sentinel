"""FastAPI entrypoint for Twin-Drift Sentinel."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import pyarrow.parquet as pq
from fastapi import FastAPI
from pydantic import BaseModel

from src.config import Settings, settings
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


def create_app(app_settings: Settings | None = None) -> FastAPI:
    """Application factory enabling isolated settings during testing."""
    cfg = app_settings or settings
    store = SentinelStore(cfg.db_path)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        store.init_db()
        app.state.store = store
        app.state.settings = cfg
        yield

    application = FastAPI(
        title="Twin-Drift Sentinel API",
        version="0.1.0",
        lifespan=lifespan,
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

    return application


app = create_app()
