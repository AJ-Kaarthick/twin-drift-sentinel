"""Pydantic v2 schemas for streaming state, drift injection, and SSE payloads."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

DetectorLiteral = Literal["adwin", "kswin"]
DriftModeLiteral = Literal["load_surge", "covariate", "novel_attack"]
EngineStateLiteral = Literal["idle", "running", "paused", "completed", "error"]
DriftStateLiteral = Literal["stable", "warning", "drifting"]


class StreamStartRequest(BaseModel):
    """Request payload to start or resume stream replay."""

    speed_ms: int = 400
    detector: DetectorLiteral | None = None
    budget_ratio: float | None = Field(default=None, gt=0.0, le=1.0)

    @field_validator("speed_ms", mode="after")
    @classmethod
    def clamp_speed_ms(cls, value: int) -> int:
        return max(100, min(3000, int(value)))


class DriftInjectRequest(BaseModel):
    """Request payload to inject a controlled synthetic drift scenario."""

    mode: DriftModeLiteral = "load_surge"
    magnitude: float = Field(default=2.5, gt=0.0, le=10.0)
    duration_ticks: int = Field(default=25, ge=1, le=200)


class FeatureDeviationItem(BaseModel):
    """Signed residual deviation for a single telemetry feature."""

    feature: str
    residual: float


class AlertSummary(BaseModel):
    """Compact alert summary emitted per high-scoring flow."""

    id: str
    tick: int
    flow_index: int
    hybrid_score: float
    unsupervised_score: float
    residual_norm: float
    dbscan_outlier: bool
    bmu: list[int]
    top_deviations: list[FeatureDeviationItem]


class RollingMetricsSchema(BaseModel):
    """Rolling observability metrics for a tick."""

    rolling_fpr: float
    anomaly_rate: float
    alert_count: int
    total_alerts: int
    labeled_count: int
    pending_count: int
    budget_utilization: float
    rf_active: bool
    rf_version: int
    latency_ms: float


class TickTelemetry(BaseModel):
    """Slimmed per-tick telemetry payload broadcast over SSE and retained in ring buffers."""

    tick: int
    start_index: int
    end_index: int
    batch_size: int
    drift_injected: bool
    drift_mode: str | None
    drift_state: DriftStateLiteral
    drift_detected: bool
    adaptation_applied: bool
    adaptation_skipped_reason: str | None = None
    mean_residual_norm: float
    residual_shift_ratio: float
    mean_unsupervised_score: float
    mean_hybrid_score: float
    dbscan_outlier_count: int
    metrics: RollingMetricsSchema
    u_matrix: list[list[float]]
    bmu_hit_grid: list[list[int]]
    bmu_anomaly_grid: list[list[float]]
    alerts: list[AlertSummary]


class DriftEventPayload(BaseModel):
    """Drift event persisted to SQLite and emitted over SSE."""

    tick: int
    detector: str
    metric_value: float
    magnitude: float
    adaptation_applied: bool
    adaptation_skipped_reason: str | None = None
    created_at: str


class ModelUpdatePayload(BaseModel):
    """Payload emitted over SSE after an analyst label retrains the RF meta-classifier."""

    item_id: str
    label: Literal["attack", "normal"]
    rf_version: int
    rf_active: bool
    labeled_count: int
    fpr_before: float
    fpr_after: float
    blend_weight: float


class StateSnapshotResponse(BaseModel):
    """Hydration snapshot returned on initial page load and SSE connect."""

    engine_state: EngineStateLiteral
    speed_ms: int
    detector: DetectorLiteral
    budget_ratio: float
    current_tick: int
    total_ticks: int
    latest_metrics: RollingMetricsSchema | None
    u_matrix: list[list[float]]
    bmu_hit_grid: list[list[int]]
    bmu_anomaly_grid: list[list[float]]
    recent_ticks: list[TickTelemetry]
    recent_alerts: list[AlertSummary]
    recent_drift_events: list[DriftEventPayload]
    pending_triage_count: int
    rf_version: int
    labeled_count: int
    budget_used_pct: float
    last_error: str | None = None
