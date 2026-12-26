"""Pydantic v2 schemas for human-in-the-loop active learning triage."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class FeatureDeviationSchema(BaseModel):
    """Signed residual deviation for analyst explainability."""

    feature: str
    residual: float


class TriageItemSchema(BaseModel):
    """Pending uncertain flow awaiting analyst verdict."""

    id: str
    tick: int
    flow_index: int
    uncertainty: float
    unsupervised_score: float
    hybrid_score: float
    residual_norm: float
    dbscan_outlier: bool
    bmu: list[int]
    attack_cat: str
    top_deviations: list[FeatureDeviationSchema]


class TriageLabelRecord(BaseModel):
    """Persisted analyst label decision from SQLite."""

    id: str
    tick: int
    flow_index: int
    label: str
    uncertainty: float
    unsupervised_score: float
    fpr_before: float | None = None
    fpr_after: float | None = None
    created_at: str


class TriageQueueResponse(BaseModel):
    """Current pending queue, label history, budget utilization, and RF model status."""

    pending: list[TriageItemSchema]
    history: list[TriageLabelRecord]
    labeled_count: int
    budget_ratio: float
    budget_used_pct: float
    rf_version: int
    rf_active: bool


class TriageLabelRequest(BaseModel):
    """Analyst verdict submission payload."""

    label: Literal["attack", "normal"]


class TriageLabelResponse(BaseModel):
    """Result returned immediately after recording a triage verdict and retraining RF."""

    item_id: str
    label: Literal["attack", "normal"]
    rf_version: int
    rf_active: bool
    labeled_count: int
    fpr_before: float
    fpr_after: float
