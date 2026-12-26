"""Active learning triage queue and analyst verdict endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from src.runtime.replay_worker import ReplayWorker
from src.schemas.triage import (
    TriageLabelRequest,
    TriageLabelResponse,
    TriageQueueResponse,
)

router = APIRouter(tags=["triage"])


def _get_worker(request: Request) -> ReplayWorker:
    return request.app.state.worker  # type: ignore[no-any-return]


@router.get("/triage/queue", response_model=TriageQueueResponse)
def get_triage_queue(request: Request) -> TriageQueueResponse:
    """Return pending uncertain flows, label history, budget usage, and RF status."""
    return _get_worker(request).get_triage_queue()


@router.post("/triage/{item_id}/label", response_model=TriageLabelResponse)
def submit_triage_label(
    item_id: str,
    payload: TriageLabelRequest,
    request: Request,
) -> TriageLabelResponse:
    """Record an analyst verdict, retrain RF immediately, and broadcast model_updated."""
    try:
        return _get_worker(request).submit_triage_label(item_id, payload.label)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
