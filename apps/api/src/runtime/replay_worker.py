"""Dedicated background worker owning TwinHybridEngine replay and SSE pub/sub."""

from __future__ import annotations

import asyncio
import logging
import math
import threading
from collections import deque
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any

import numpy as np

from src.config import Settings
from src.engine.pipeline import TickResult, TwinHybridEngine
from src.runtime.store import SentinelStore
from src.schemas.stream import (
    AlertSummary,
    DetectorLiteral,
    DriftEventPayload,
    DriftModeLiteral,
    EngineStateLiteral,
    FeatureDeviationItem,
    ModelUpdatePayload,
    RollingMetricsSchema,
    StateSnapshotResponse,
    TickTelemetry,
)
from src.schemas.triage import (
    FeatureDeviationSchema,
    TriageItemSchema,
    TriageLabelRecord,
    TriageLabelResponse,
    TriageQueueResponse,
)

logger = logging.getLogger(__name__)

RING_BUFFER_SIZE = 250
SUBSCRIBER_QUEUE_SIZE = 64
MAX_ALERTS_PER_TICK = 10
SOM_GRID_SIZE = 12
UNIFIED_ALERT_THRESHOLD = 0.5

SSEQueueItem = tuple[str, dict[str, Any]] | None


def _zero_float_grid() -> list[list[float]]:
    return [[0.0 for _ in range(SOM_GRID_SIZE)] for _ in range(SOM_GRID_SIZE)]


def _zero_int_grid() -> list[list[int]]:
    return [[0 for _ in range(SOM_GRID_SIZE)] for _ in range(SOM_GRID_SIZE)]


def _enqueue_drop_oldest(
    queue: asyncio.Queue[SSEQueueItem],
    item: SSEQueueItem,
) -> None:
    if queue.full():
        try:
            queue.get_nowait()
        except asyncio.QueueEmpty:
            pass
    try:
        queue.put_nowait(item)
    except asyncio.QueueFull:
        pass


class ReplayWorker:
    """Thread-safe streaming worker decoupling ML inference from FastAPI's event loop."""

    def __init__(self, settings: Settings, store: SentinelStore) -> None:
        self._settings = settings
        self._store = store

        self._lock = threading.Lock()
        self._sub_lock = threading.Lock()
        self._run_event = threading.Event()
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._thread: threading.Thread | None = None

        self._subscribers: list[tuple[asyncio.AbstractEventLoop, asyncio.Queue[SSEQueueItem]]] = []

        self._engine: TwinHybridEngine | None = None
        self._engine_state: EngineStateLiteral = "idle"
        self._last_error: str | None = None
        self._speed_ms: int = 400
        self._detector: DetectorLiteral = "adwin"
        self._budget_ratio: float = float(settings.label_budget_ratio)
        self._total_ticks: int = 0
        self._current_tick: int = 0
        self._dataset_ready: bool = False

        self._u_matrix: list[list[float]] = _zero_float_grid()
        self._bmu_hit_grid: list[list[int]] = _zero_int_grid()
        self._bmu_anomaly_grid: list[list[float]] = _zero_float_grid()
        self._latest_metrics: RollingMetricsSchema | None = None

        # Strictly bounded ring buffers (zero unbounded memory growth).
        self._recent_ticks: deque[TickTelemetry] = deque(maxlen=RING_BUFFER_SIZE)
        self._recent_alerts: deque[AlertSummary] = deque(maxlen=RING_BUFFER_SIZE)
        self._recent_drift_events: deque[DriftEventPayload] = deque(maxlen=RING_BUFFER_SIZE)

    def _build_engine(self) -> TwinHybridEngine:
        return TwinHybridEngine(
            dataset_path=self._settings.dataset_path,
            warmup_rows=self._settings.warmup_rows,
            batch_size=self._settings.batch_size,
            label_budget_ratio=self._budget_ratio,
            dbscan_window_size=self._settings.dbscan_window_size,
            alert_threshold=UNIFIED_ALERT_THRESHOLD,
            detector=self._detector,
            sampling_strategy="uncertainty",
        )

    def _reset_buffers(self) -> None:
        self._u_matrix = _zero_float_grid()
        self._bmu_hit_grid = _zero_int_grid()
        self._bmu_anomaly_grid = _zero_float_grid()
        self._latest_metrics = None
        self._last_error = None
        self._current_tick = 0
        self._recent_ticks.clear()
        self._recent_alerts.clear()
        self._recent_drift_events.clear()

    def initialize(self) -> None:
        """Reset stale session state, warm up engine, and spawn background daemon thread."""
        with self._lock:
            self._store.reset_session()
            self._reset_buffers()
            if self._settings.dataset_path.is_file():
                try:
                    engine = self._build_engine()
                    info = engine.initialize_warmup()
                    self._engine = engine
                    self._total_ticks = int(
                        math.ceil(int(info["remaining_rows"]) / self._settings.batch_size)
                    )
                    self._dataset_ready = True
                    self._engine_state = "idle"
                except Exception as exc:
                    logger.warning("ReplayWorker warmup deferred: %s", exc)
                    self._engine = None
                    self._total_ticks = 0
                    self._dataset_ready = False
                    self._engine_state = "error"
                    self._last_error = str(exc)
            else:
                self._engine = None
                self._total_ticks = 0
                self._dataset_ready = False
                self._engine_state = "idle"

        if self._thread is None or not self._thread.is_alive():
            self._stop_event.clear()
            self._run_event.clear()
            self._wake_event.clear()
            self._thread = threading.Thread(
                target=self._loop,
                name="twin-drift-replay-worker",
                daemon=True,
            )
            self._thread.start()

    def shutdown(self) -> None:
        """Stop the background worker cleanly and wake all SSE subscribers to exit."""
        self._stop_event.set()
        self._run_event.set()
        self._wake_event.set()
        with self._sub_lock:
            subs = list(self._subscribers)
        for loop, queue in subs:
            try:
                loop.call_soon_threadsafe(_enqueue_drop_oldest, queue, None)
            except RuntimeError:
                continue
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=3.0)
        self._thread = None

    def subscribe(self, loop: asyncio.AbstractEventLoop) -> asyncio.Queue[SSEQueueItem]:
        """Register an SSE subscriber with a bounded drop-oldest queue."""
        queue: asyncio.Queue[SSEQueueItem] = asyncio.Queue(maxsize=SUBSCRIBER_QUEUE_SIZE)
        with self._sub_lock:
            self._subscribers.append((loop, queue))
        return queue

    def unsubscribe(self, queue: asyncio.Queue[SSEQueueItem]) -> None:
        """Remove an SSE subscriber queue."""
        with self._sub_lock:
            self._subscribers = [pair for pair in self._subscribers if pair[1] is not queue]

    def _broadcast(self, event: str, data: dict[str, Any]) -> None:
        with self._sub_lock:
            subs = list(self._subscribers)
        for loop, queue in subs:
            try:
                loop.call_soon_threadsafe(_enqueue_drop_oldest, queue, (event, data))
            except RuntimeError:
                continue

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            if not self._run_event.is_set():
                self._run_event.wait(timeout=0.25)
                continue

            completion_snap: dict[str, Any] | None = None
            error_snap: dict[str, Any] | None = None
            tick_payload: TickTelemetry | None = None
            drift_payload: DriftEventPayload | None = None
            enqueued_payload: list[dict[str, Any]] = []
            speed_ms = 400

            with self._lock:
                if not self._run_event.is_set() or self._stop_event.is_set():
                    continue
                if self._engine is None or not self._engine.has_more:
                    if self._engine is not None and not self._engine.has_more:
                        self._engine_state = "completed"
                    self._run_event.clear()
                    completion_snap = self._build_snapshot_unlocked().model_dump()
                else:
                    speed_ms = self._speed_ms
                    try:
                        result = self._engine.step_batch()
                        tick_payload, drift_payload, enqueued_payload = (
                            self._process_tick_unlocked(result)
                        )
                        if not self._engine.has_more:
                            self._engine_state = "completed"
                            self._run_event.clear()
                            completion_snap = self._build_snapshot_unlocked().model_dump()
                    except Exception as exc:
                        logger.exception("ReplayWorker tick failed: %s", exc)
                        self._engine_state = "error"
                        self._last_error = str(exc)
                        self._run_event.clear()
                        error_snap = self._build_snapshot_unlocked().model_dump()

            # Broadcast outside self._lock so event delivery never stalls REST handlers.
            if tick_payload is not None:
                self._broadcast("tick", tick_payload.model_dump())
            if drift_payload is not None:
                self._broadcast("drift_alert", drift_payload.model_dump())
            if enqueued_payload:
                self._broadcast(
                    "triage_enqueued",
                    {"tick": tick_payload.tick if tick_payload else 0, "items": enqueued_payload},
                )
            if completion_snap is not None:
                self._broadcast("snapshot", completion_snap)
            if error_snap is not None:
                self._broadcast("snapshot", error_snap)
                continue

            # Sleep outside lock so REST handlers stay completely responsive.
            self._wake_event.wait(timeout=max(0.05, speed_ms / 1000.0))
            self._wake_event.clear()

    def _process_tick_unlocked(
        self,
        result: TickResult,
    ) -> tuple[TickTelemetry, DriftEventPayload | None, list[dict[str, Any]]]:
        u_grid = np.round(result.u_matrix, 4).tolist()
        hit_grid = result.bmu_hit_grid.astype(int).tolist()
        anom_grid = np.round(result.bmu_anomaly_grid, 4).tolist()

        # Select up to MAX_ALERTS_PER_TICK highest-scoring flows for compact SSE telemetry.
        rank_scores = np.maximum(result.hybrid_scores, result.unsupervised_scores)
        top_order = np.argsort(rank_scores)[::-1]
        alerts: list[AlertSummary] = []
        for idx_np in top_order:
            i = int(idx_np)
            h_score = float(result.hybrid_scores[i])
            u_score = float(result.unsupervised_scores[i])
            if max(h_score, u_score) < UNIFIED_ALERT_THRESHOLD and len(alerts) > 0:
                break
            devs = [
                FeatureDeviationItem(feature=d.feature, residual=round(float(d.residual), 4))
                for d in result.top_deviations.get(i, [])
            ]
            alerts.append(
                AlertSummary(
                    id=f"t{result.tick}-f{result.start_index + i}",
                    tick=result.tick,
                    flow_index=result.start_index + i,
                    hybrid_score=round(h_score, 4),
                    unsupervised_score=round(u_score, 4),
                    residual_norm=round(float(result.residual_norms[i]), 4),
                    dbscan_outlier=bool(result.dbscan_outliers[i]),
                    bmu=[int(result.bmu_coords[i][0]), int(result.bmu_coords[i][1])],
                    top_deviations=devs,
                )
            )
            if len(alerts) >= MAX_ALERTS_PER_TICK:
                break

        metrics = RollingMetricsSchema(**asdict(result.metrics))
        tick_payload = TickTelemetry(
            tick=result.tick,
            start_index=result.start_index,
            end_index=result.end_index,
            batch_size=result.batch_size,
            drift_injected=result.drift_injected,
            drift_mode=result.drift_mode,
            drift_state=result.drift_update.state,
            drift_detected=result.drift_update.drift_detected,
            adaptation_applied=result.adaptation_applied,
            adaptation_skipped_reason=result.adaptation_skipped_reason,
            mean_residual_norm=round(result.mean_residual_norm, 4),
            residual_shift_ratio=round(result.residual_shift_ratio, 4),
            mean_unsupervised_score=round(result.mean_unsupervised_score, 4),
            mean_hybrid_score=round(result.mean_hybrid_score, 4),
            dbscan_outlier_count=result.dbscan_outlier_count,
            metrics=metrics,
            u_matrix=u_grid,
            bmu_hit_grid=hit_grid,
            bmu_anomaly_grid=anom_grid,
            alerts=alerts,
        )

        self._current_tick = result.tick
        self._u_matrix = u_grid
        self._bmu_hit_grid = hit_grid
        self._bmu_anomaly_grid = anom_grid
        self._latest_metrics = metrics
        self._recent_ticks.append(tick_payload)
        for alert in alerts:
            self._recent_alerts.append(alert)

        drift_payload: DriftEventPayload | None = None
        if result.drift_update.drift_detected:
            created_at = datetime.now(UTC).isoformat()
            self._store.record_drift_event(
                tick=result.tick,
                detector=result.drift_update.detector,
                metric_value=float(result.drift_update.metric_value),
                magnitude=float(result.drift_update.magnitude),
                adaptation_applied=result.adaptation_applied,
                created_at=created_at,
            )
            drift_payload = DriftEventPayload(
                tick=result.tick,
                detector=result.drift_update.detector,
                metric_value=round(float(result.drift_update.metric_value), 4),
                magnitude=round(float(result.drift_update.magnitude), 4),
                adaptation_applied=result.adaptation_applied,
                adaptation_skipped_reason=result.adaptation_skipped_reason,
                created_at=created_at,
            )
            self._recent_drift_events.append(drift_payload)

        enqueued_payload = [
            {
                "id": item.id,
                "tick": item.tick,
                "flow_index": item.flow_index,
                "uncertainty": round(item.uncertainty, 4),
                "unsupervised_score": round(item.unsupervised_score, 4),
                "hybrid_score": round(item.hybrid_score, 4),
                "residual_norm": round(item.residual_norm, 4),
                "dbscan_outlier": item.dbscan_outlier,
                "bmu": list(item.bmu),
                "attack_cat": item.attack_cat,
                "top_deviations": [
                    {"feature": d.feature, "residual": round(d.residual, 4)}
                    for d in item.top_deviations
                ],
            }
            for item in result.newly_enqueued
        ]
        return tick_payload, drift_payload, enqueued_payload

    def start(
        self,
        *,
        speed_ms: int = 400,
        detector: DetectorLiteral | None = None,
        budget_ratio: float | None = None,
    ) -> StateSnapshotResponse:
        """Start or resume background replay, re-initializing if detector/budget changed."""
        with self._lock:
            self._speed_ms = max(100, min(3000, int(speed_ms)))
            self._last_error = None
            config_changed = False
            if detector is not None and detector != self._detector:
                self._detector = detector
                config_changed = True
            if budget_ratio is not None and abs(budget_ratio - self._budget_ratio) > 1e-9:
                self._budget_ratio = float(budget_ratio)
                config_changed = True

            if self._engine is None or config_changed:
                if not self._settings.dataset_path.is_file():
                    raise FileNotFoundError(
                        f"Processed dataset not found at {self._settings.dataset_path}."
                    )
                engine = self._build_engine()
                info = engine.initialize_warmup()
                self._engine = engine
                self._total_ticks = int(
                    math.ceil(int(info["remaining_rows"]) / self._settings.batch_size)
                )
                self._dataset_ready = True
                self._reset_buffers()
                if config_changed:
                    self._store.reset_session()

            if self._engine.has_more:
                self._engine_state = "running"
                self._run_event.set()
                self._wake_event.set()
            else:
                self._engine_state = "completed"
                self._run_event.clear()

            snap = self._build_snapshot_unlocked()
        self._broadcast("snapshot", snap.model_dump())
        return snap

    def pause(self) -> StateSnapshotResponse:
        """Pause background stream replay atomically with state transition."""
        with self._lock:
            self._run_event.clear()
            self._wake_event.set()
            if self._engine_state == "running":
                self._engine_state = "paused"
            snap = self._build_snapshot_unlocked()
        self._broadcast("snapshot", snap.model_dump())
        return snap

    def reset(self) -> StateSnapshotResponse:
        """Reset engine state atomically and clear session tables while keeping benchmarks."""
        with self._lock:
            self._run_event.clear()
            self._wake_event.set()
            self._store.reset_session()
            self._reset_buffers()
            if self._settings.dataset_path.is_file():
                engine = self._build_engine()
                info = engine.initialize_warmup()
                self._engine = engine
                self._total_ticks = int(
                    math.ceil(int(info["remaining_rows"]) / self._settings.batch_size)
                )
                self._dataset_ready = True
            else:
                self._engine = None
                self._total_ticks = 0
                self._dataset_ready = False
            self._engine_state = "idle"
            snap = self._build_snapshot_unlocked()
        self._broadcast("snapshot", snap.model_dump())
        return snap

    def inject_drift(
        self,
        *,
        mode: DriftModeLiteral,
        magnitude: float = 2.5,
        duration_ticks: int = 25,
    ) -> dict[str, Any]:
        """Schedule synthetic drift injection on the live engine."""
        with self._lock:
            if self._engine is None:
                raise RuntimeError("Replay engine is not initialized.")
            self._engine.inject_drift(
                mode,
                magnitude=magnitude,
                duration_ticks=duration_ticks,
            )
            return {
                "status": "scheduled",
                "mode": mode,
                "magnitude": magnitude,
                "duration_ticks": duration_ticks,
            }

    def get_snapshot(self) -> StateSnapshotResponse:
        """Return a thread-safe hydration snapshot."""
        with self._lock:
            return self._build_snapshot_unlocked()

    def _build_snapshot_unlocked(self) -> StateSnapshotResponse:
        pending_count = 0
        rf_version = 0
        labeled_count = 0
        budget_used_pct = 0.0
        if self._engine is not None:
            snap = self._engine.get_snapshot()
            pending_count = len(snap["pending_queue"])
            if self._latest_metrics is not None:
                rf_version = self._latest_metrics.rf_version
                labeled_count = self._latest_metrics.labeled_count
                budget_used_pct = round(self._latest_metrics.budget_utilization * 100.0, 2)

        return StateSnapshotResponse(
            engine_state=self._engine_state,
            speed_ms=self._speed_ms,
            detector=self._detector,
            budget_ratio=self._budget_ratio,
            current_tick=self._current_tick,
            total_ticks=self._total_ticks,
            latest_metrics=self._latest_metrics,
            u_matrix=self._u_matrix,
            bmu_hit_grid=self._bmu_hit_grid,
            bmu_anomaly_grid=self._bmu_anomaly_grid,
            recent_ticks=list(self._recent_ticks),
            recent_alerts=list(self._recent_alerts),
            recent_drift_events=list(self._recent_drift_events),
            pending_triage_count=pending_count,
            rf_version=rf_version,
            labeled_count=labeled_count,
            budget_used_pct=budget_used_pct,
            last_error=self._last_error,
        )

    def get_triage_queue(self) -> TriageQueueResponse:
        """Return pending uncertain flows, persisted history, budget usage, and RF status."""
        with self._lock:
            history = [TriageLabelRecord(**row) for row in self._store.list_triage_labels()]
            if self._engine is None:
                return TriageQueueResponse(
                    pending=[],
                    history=history,
                    labeled_count=len(history),
                    budget_ratio=self._budget_ratio,
                    budget_used_pct=0.0,
                    rf_version=0,
                    rf_active=False,
                )

            snap = self._engine.get_snapshot()
            pending = [
                TriageItemSchema(
                    id=item["id"],
                    tick=item["tick"],
                    flow_index=item["flow_index"],
                    uncertainty=round(float(item["uncertainty"]), 4),
                    unsupervised_score=round(float(item["unsupervised_score"]), 4),
                    hybrid_score=round(float(item["hybrid_score"]), 4),
                    residual_norm=round(float(item["residual_norm"]), 4),
                    dbscan_outlier=bool(item["dbscan_outlier"]),
                    bmu=[int(item["bmu"][0]), int(item["bmu"][1])],
                    attack_cat=str(item["attack_cat"]),
                    top_deviations=[
                        FeatureDeviationSchema(
                            feature=d["feature"],
                            residual=round(float(d["residual"]), 4),
                        )
                        for d in item["top_deviations"]
                    ],
                )
                for item in snap["pending_queue"]
            ]
            metrics = snap.get("metrics") or {}
            return TriageQueueResponse(
                pending=pending,
                history=history,
                labeled_count=int(metrics.get("labeled_count", len(history))),
                budget_ratio=self._budget_ratio,
                budget_used_pct=round(float(metrics.get("budget_utilization", 0.0)) * 100.0, 2),
                rf_version=int(metrics.get("rf_version", 0)),
                rf_active=bool(metrics.get("rf_active", False)),
            )

    def submit_triage_label(self, item_id: str, label: str) -> TriageLabelResponse:
        """Record an analyst verdict, retrain RF immediately, persist, and broadcast SSE."""
        with self._lock:
            if self._engine is None:
                raise KeyError(f"Triage item '{item_id}' not found.")

            # Measure out-of-sample FPR excluding already-labeled flows.
            fpr_before = round(self._engine.estimate_recent_fpr(), 4)
            outcome = self._engine.submit_label(item_id, label)  # type: ignore[arg-type]
            fpr_after = round(self._engine.estimate_recent_fpr(), 4)

            self._store.record_triage_label(
                label_id=str(outcome["id"]),
                tick=int(outcome["tick"]),
                flow_index=int(outcome["flow_index"]),
                label=str(outcome["label"]),
                uncertainty=float(outcome["uncertainty"]),
                unsupervised_score=float(outcome["unsupervised_score"]),
                fpr_before=fpr_before,
                fpr_after=fpr_after,
            )

            if self._latest_metrics is not None:
                self._latest_metrics = self._latest_metrics.model_copy(
                    update={
                        "labeled_count": int(outcome["labeled_count"]),
                        "rf_version": int(outcome["rf_version"]),
                        "rf_active": bool(outcome["rf_active"]),
                        "pending_count": max(0, self._latest_metrics.pending_count - 1),
                    }
                )

            update_event = ModelUpdatePayload(
                item_id=str(outcome["id"]),
                label=label,  # type: ignore[arg-type]
                rf_version=int(outcome["rf_version"]),
                rf_active=bool(outcome["rf_active"]),
                labeled_count=int(outcome["labeled_count"]),
                fpr_before=fpr_before,
                fpr_after=fpr_after,
                blend_weight=round(float(outcome["blend_weight"]), 4),
            )

        self._broadcast("model_updated", update_event.model_dump())
        return TriageLabelResponse(
            item_id=update_event.item_id,
            label=update_event.label,
            rf_version=update_event.rf_version,
            rf_active=update_event.rf_active,
            labeled_count=update_event.labeled_count,
            fpr_before=fpr_before,
            fpr_after=fpr_after,
        )
