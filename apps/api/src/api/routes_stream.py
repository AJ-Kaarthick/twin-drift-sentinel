"""REST and SSE streaming endpoints for real-time telemetry replay."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from src.runtime.replay_worker import ReplayWorker
from src.schemas.stream import (
    DriftInjectRequest,
    StateSnapshotResponse,
    StreamStartRequest,
)

router = APIRouter(tags=["stream"])

HEARTBEAT_INTERVAL_SEC = 15.0


def _get_worker(request: Request) -> ReplayWorker:
    return request.app.state.worker  # type: ignore[no-any-return]


def _format_sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


@router.get("/state/snapshot", response_model=StateSnapshotResponse)
def get_state_snapshot(request: Request) -> StateSnapshotResponse:
    """Return full hydration snapshot of current stream state."""
    return _get_worker(request).get_snapshot()


@router.post("/stream/start", response_model=StateSnapshotResponse)
def start_stream(payload: StreamStartRequest, request: Request) -> StateSnapshotResponse:
    """Start or resume background replay with optional speed/detector/budget config."""
    try:
        return _get_worker(request).start(
            speed_ms=payload.speed_ms,
            detector=payload.detector,
            budget_ratio=payload.budget_ratio,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/stream/pause", response_model=StateSnapshotResponse)
def pause_stream(request: Request) -> StateSnapshotResponse:
    """Pause background replay immediately."""
    return _get_worker(request).pause()


@router.post("/stream/reset", response_model=StateSnapshotResponse)
def reset_stream(request: Request) -> StateSnapshotResponse:
    """Reset replay engine and clear session tables while keeping benchmark history."""
    return _get_worker(request).reset()


@router.post("/stream/inject-drift")
def inject_drift(payload: DriftInjectRequest, request: Request) -> dict[str, Any]:
    """Schedule a synthetic drift scenario on the live replay stream."""
    try:
        return _get_worker(request).inject_drift(
            mode=payload.mode,
            magnitude=payload.magnitude,
            duration_ticks=payload.duration_ticks,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/stream/events")
async def stream_events(request: Request) -> StreamingResponse:
    """Server-Sent Events endpoint emitting initial snapshot, live ticks, and heartbeats."""
    worker = _get_worker(request)
    loop = asyncio.get_running_loop()
    queue = worker.subscribe(loop)
    # Capture snapshot after subscribing (outside async generator I/O) and track tick watermark
    # so clients never receive duplicate ticks between initial snapshot and first live event.
    initial = worker.get_snapshot().model_dump()
    snapshot_tick = int(initial["current_tick"])

    async def event_generator() -> AsyncIterator[str]:
        try:
            yield _format_sse("snapshot", initial)

            while True:
                if await request.is_disconnected():
                    break
                try:
                    item = await asyncio.wait_for(
                        queue.get(),
                        timeout=HEARTBEAT_INTERVAL_SEC,
                    )
                    if item is None:
                        # Shutdown sentinel emitted by ReplayWorker.shutdown().
                        break
                    event_name, event_data = item
                    if event_name == "tick" and int(event_data.get("tick", 0)) <= snapshot_tick:
                        continue
                    yield _format_sse(event_name, event_data)
                except TimeoutError:
                    yield _format_sse("heartbeat", {"status": "alive"})
        finally:
            worker.unsubscribe(queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
