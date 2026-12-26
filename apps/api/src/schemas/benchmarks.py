"""Pydantic v2 schemas for offline benchmark summaries and background jobs."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class DatasetProfileSchema(BaseModel):
    dataset_rows: int
    warmup_rows: int
    stream_rows: int
    stream_ticks: int
    attack_ratio: float
    attack_categories: dict[str, int]
    drift_injection_tick: int


class ModelComparisonRow(BaseModel):
    model: str
    pr_auc: float
    overall_fpr: float
    post_drift_fpr: float
    precision: float
    recall: float
    f1: float
    drift_detection_delay_ticks: int | None = None
    avg_tick_latency_ms: float
    labels_used: int


class DriftComparisonRow(BaseModel):
    scenario: str
    detector: str
    drift_detection_delay_ticks: int | None = None
    false_drift_alarms_pre_injection: int
    post_drift_fpr: float


class BudgetAblationRow(BaseModel):
    budget_pct: float
    strategy: str
    labels_used: int
    pr_auc: float
    overall_fpr: float
    post_drift_fpr: float
    f1: float


class BenchmarkSummaryResponse(BaseModel):
    """Typed payload matching benchmarks/results/latest.json."""

    run_id: str
    created_at: str
    config: dict[str, Any]
    dataset_profile: DatasetProfileSchema
    model_comparison: list[ModelComparisonRow]
    drift_comparison: list[DriftComparisonRow]
    budget_ablation: list[BudgetAblationRow]
    fpr_trajectory: list[dict[str, float | int]]


class BenchmarkRunRequest(BaseModel):
    """Optional parameters for launching an async benchmark job."""

    max_stream_rows: int | None = Field(default=None, ge=100, le=100_000)
    drift_tick: int = Field(default=120, ge=1, le=5000)


class BenchmarkRunStatusResponse(BaseModel):
    """Status of the background benchmark runner."""

    status: Literal["idle", "running", "completed", "failed"]
    job_id: str | None = None
    started_at: str | None = None
    finished_at: str | None = None
    error: str | None = None
