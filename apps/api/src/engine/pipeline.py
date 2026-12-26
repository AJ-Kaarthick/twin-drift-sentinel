"""Unified Twin-Grounded Drift-Aware Hybrid Anomaly Detection Engine."""

from __future__ import annotations

import time
from collections import deque
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from src.engine.active_learner import (
    ActiveLearner,
    SamplingStrategy,
    TriageCandidate,
    TriageLabel,
)
from src.engine.behavioral_twin import BehavioralTwin, FeatureDeviation
from src.engine.drift_detector import DetectorName, DriftDetector, DriftUpdate
from src.engine.drift_injector import DriftInjector, DriftMode
from src.engine.preprocessor import ChronologicalPreprocessor, assert_monotonic_stime
from src.engine.topology_stage import TopologyStage


@dataclass(frozen=True)
class RollingMetrics:
    """Post-hoc observability metrics computed strictly for display/evaluation."""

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


@dataclass(frozen=True)
class TickResult:
    """Complete structured output emitted for a single processed stream batch."""

    tick: int
    start_index: int
    end_index: int
    batch_size: int
    drift_injected: bool
    drift_mode: str | None
    drift_update: DriftUpdate
    adaptation_applied: bool
    adaptation_skipped_reason: str | None
    mean_residual_norm: float
    residual_shift_ratio: float
    mean_unsupervised_score: float
    mean_hybrid_score: float
    dbscan_outlier_count: int
    u_matrix: np.ndarray
    bmu_hit_grid: np.ndarray
    bmu_anomaly_grid: np.ndarray
    unsupervised_scores: np.ndarray
    hybrid_scores: np.ndarray
    residual_norms: np.ndarray
    dbscan_outliers: np.ndarray
    bmu_coords: list[tuple[int, int]]
    top_deviations: dict[int, list[FeatureDeviation]]
    newly_enqueued: list[TriageCandidate]
    metrics: RollingMetrics


class TwinHybridEngine:
    """Orchestrates preprocessing, twin residuals, topology, drift, and active learning."""

    def __init__(
        self,
        *,
        dataset_path: Path | str | None = None,
        dataframe: pd.DataFrame | None = None,
        warmup_rows: int = 4000,
        batch_size: int = 50,
        label_budget_ratio: float = 0.01,
        dbscan_window_size: int = 500,
        alert_threshold: float = 0.5,
        unsup_escape_threshold: float = 0.85,
        normal_buffer_threshold: float = 0.45,
        min_normal_adapt_count: int = 15,
        detector: DetectorName = "adwin",
        sampling_strategy: SamplingStrategy = "uncertainty",
        cooldown_ticks: int = 5,
        rolling_metric_window: int = 20,
        enable_adaptation: bool = True,
        exclude_features: list[str] | None = None,
        include_only_features: list[str] | None = None,
        random_seed: int = 42,
    ) -> None:
        if dataset_path is None and dataframe is None:
            raise ValueError("Provide either dataset_path or dataframe.")

        self.dataset_path = Path(dataset_path) if dataset_path is not None else None
        self._provided_df = dataframe.copy() if dataframe is not None else None
        self.warmup_rows = int(warmup_rows)
        self.batch_size = int(batch_size)
        self.label_budget_ratio = float(label_budget_ratio)
        self.dbscan_window_size = int(dbscan_window_size)
        self.alert_threshold = float(alert_threshold)
        self.unsup_escape_threshold = float(unsup_escape_threshold)
        self.normal_buffer_threshold = float(normal_buffer_threshold)
        self.min_normal_adapt_count = max(5, int(min_normal_adapt_count))
        self.detector_name: DetectorName = detector
        self.sampling_strategy: SamplingStrategy = sampling_strategy
        self.cooldown_ticks = int(cooldown_ticks)
        self.rolling_metric_window = int(rolling_metric_window)
        self.enable_adaptation = bool(enable_adaptation)
        self.exclude_features = list(exclude_features) if exclude_features else None
        self.include_only_features = (
            list(include_only_features) if include_only_features is not None else None
        )
        self.random_seed = int(random_seed)

        self._df: pd.DataFrame | None = None
        self._preprocessor = ChronologicalPreprocessor(
            exclude_features=self.exclude_features,
            include_only_features=self.include_only_features,
        )
        self._twin = BehavioralTwin()
        self._topology = TopologyStage(
            dbscan_window_size=self.dbscan_window_size,
            random_seed=self.random_seed,
        )
        self._drift = DriftDetector(
            detector=self.detector_name,
            cooldown_ticks=self.cooldown_ticks,
            seed=self.random_seed,
        )
        self._learner = ActiveLearner(
            budget_ratio=self.label_budget_ratio,
            sampling_strategy=self.sampling_strategy,
            unsup_escape_threshold=self.unsup_escape_threshold,
            random_seed=self.random_seed,
        )
        self._injector = DriftInjector(random_seed=self.random_seed)

        # Bounded unsupervised buffers for post-drift adaptation (zero ground-truth label use).
        self._normal_ctx_buf: deque[np.ndarray] = deque(maxlen=250)
        self._normal_tgt_buf: deque[np.ndarray] = deque(maxlen=250)
        self._normal_feat_buf: deque[np.ndarray] = deque(maxlen=250)

        # Bounded rolling evaluation buffers (ground-truth labels used strictly post-hoc).
        self._recent_fp: deque[int] = deque(maxlen=self.rolling_metric_window)
        self._recent_neg: deque[int] = deque(maxlen=self.rolling_metric_window)
        self._recent_alerts: deque[int] = deque(maxlen=self.rolling_metric_window)
        self._recent_counts: deque[int] = deque(maxlen=self.rolling_metric_window)
        self._recent_eval_batches: deque[tuple[list[str], np.ndarray, np.ndarray, np.ndarray]] = (
            deque(maxlen=10)
        )
        self._labeled_item_ids: set[str] = set()
        self._drift_events: deque[dict[str, Any]] = deque(maxlen=100)

        self._warmup_residual_mean: float = 1.0
        self._tick = 0
        self._cursor = 0
        self._total_alerts = 0
        self._initialized = False
        self._last_result: TickResult | None = None

    @property
    def is_initialized(self) -> bool:
        return self._initialized

    @property
    def total_rows(self) -> int:
        return len(self._df) if self._df is not None else 0

    @property
    def has_more(self) -> bool:
        return self._df is not None and self._cursor < len(self._df)

    @property
    def tick(self) -> int:
        return self._tick

    @property
    def warmup_r2_per_target(self) -> dict[str, float]:
        return dict(self._twin.warmup_r2_per_target)

    @property
    def warmup_mean_r2(self) -> float:
        return float(self._twin.warmup_mean_r2)

    @property
    def warmup_residual_mean(self) -> float:
        return float(self._warmup_residual_mean)

    def _load_dataframe(self) -> pd.DataFrame:
        if self._provided_df is not None:
            df = self._provided_df.copy()
            assert_monotonic_stime(df)
            return df
        assert self.dataset_path is not None
        return ChronologicalPreprocessor.load_parquet(self.dataset_path)

    def initialize_warmup(self) -> dict[str, Any]:
        """Fit preprocessor, twin, and topology strictly on [0:warmup_rows]."""
        df = self._load_dataframe()
        if len(df) <= self.warmup_rows:
            raise ValueError(
                f"Dataset has {len(df)} rows, must exceed warmup_rows={self.warmup_rows}."
            )
        self._df = df

        df_warmup = df.iloc[: self.warmup_rows]
        self._preprocessor = ChronologicalPreprocessor(
            exclude_features=self.exclude_features,
            include_only_features=self.include_only_features,
        ).fit_warmup(df_warmup)
        warm_batch = self._preprocessor.transform_batch(df_warmup)

        self._twin = BehavioralTwin(
            feature_names=self._preprocessor.telemetry_target_cols
        ).fit_warmup(warm_batch.context, warm_batch.telemetry)
        warm_pred = self._twin.predict_and_residuals(warm_batch.context, warm_batch.telemetry)
        self._warmup_residual_mean = float(max(np.mean(warm_pred.residual_norms), 1e-6))
        warm_features = np.hstack([warm_batch.telemetry, warm_pred.residuals])

        self._topology = TopologyStage(
            dbscan_window_size=self.dbscan_window_size,
            random_seed=self.random_seed,
        ).fit_warmup(warm_features, residual_norms=warm_pred.residual_norms)

        self._drift = DriftDetector(
            detector=self.detector_name,
            cooldown_ticks=self.cooldown_ticks,
            seed=self.random_seed,
        )
        self._learner = ActiveLearner(
            budget_ratio=self.label_budget_ratio,
            sampling_strategy=self.sampling_strategy,
            unsup_escape_threshold=self.unsup_escape_threshold,
            random_seed=self.random_seed,
        )
        self._injector = DriftInjector(random_seed=self.random_seed)

        self._normal_ctx_buf.clear()
        self._normal_tgt_buf.clear()
        self._normal_feat_buf.clear()
        self._recent_fp.clear()
        self._recent_neg.clear()
        self._recent_alerts.clear()
        self._recent_counts.clear()
        self._recent_eval_batches.clear()
        self._labeled_item_ids.clear()
        self._drift_events.clear()

        self._tick = 0
        self._cursor = self.warmup_rows
        self._total_alerts = 0
        self._last_result = None
        self._initialized = True

        return {
            "total_rows": len(df),
            "warmup_rows": self.warmup_rows,
            "remaining_rows": len(df) - self.warmup_rows,
            "batch_size": self.batch_size,
            "pca_components": self._topology.n_pca_components_,
            "dbscan_eps": round(self._topology.eps_, 4),
            "warmup_mean_r2": round(self._twin.warmup_mean_r2, 4),
            "warmup_residual_mean": round(self._warmup_residual_mean, 4),
        }

    def reset(self) -> dict[str, Any]:
        """Reset streaming state and re-initialize strictly from warmup."""
        return self.initialize_warmup()

    def inject_drift(
        self,
        mode: DriftMode,
        *,
        magnitude: float = 2.5,
        duration_ticks: int = 20,
    ) -> None:
        """Schedule a controlled drift injection over upcoming ticks."""
        self._injector.trigger(mode, magnitude=magnitude, duration_ticks=duration_ticks)

    def submit_label(self, item_id: str, label: TriageLabel) -> dict[str, Any]:
        """Submit an analyst triage label to the active learner."""
        outcome = self._learner.submit_label(item_id, label)
        self._labeled_item_ids.add(item_id)
        return outcome

    def estimate_recent_fpr(self) -> float:
        """Re-score recent unlabeled flows using the current hybrid model (strictly OOS)."""
        if not self._recent_eval_batches:
            return 0.0
        fp_total = 0
        neg_total = 0
        for item_ids, meta_x, unsup_s, labels in self._recent_eval_batches:
            unlabeled_mask = np.array(
                [fid not in self._labeled_item_ids for fid in item_ids],
                dtype=bool,
            )
            if not np.any(unlabeled_mask):
                continue
            hybrid = self._learner.score_hybrid(meta_x[unlabeled_mask], unsup_s[unlabeled_mask])
            unsup = unsup_s[unlabeled_mask]
            alerts = (hybrid >= self.alert_threshold) | (unsup >= self.unsup_escape_threshold)
            negatives = labels[unlabeled_mask] == 0
            fp_total += int(np.sum(alerts & negatives))
            neg_total += int(np.sum(negatives))
        return float(fp_total / neg_total) if neg_total > 0 else 0.0

    def step_batch(self) -> TickResult:
        """Advance the chronological stream by one batch and return structured telemetry."""
        if not self._initialized or self._df is None:
            raise RuntimeError("Call initialize_warmup() before step_batch().")
        if self._cursor >= len(self._df):
            raise StopIteration("End of chronological stream reached.")

        t0 = time.perf_counter()

        start_idx = self._cursor
        end_idx = min(start_idx + self.batch_size, len(self._df))
        raw_batch = self._df.iloc[start_idx:end_idx]
        self._cursor = end_idx
        self._tick += 1

        active_mode = self._injector.mode if self._injector.is_active else None
        df_batch, drift_injected = self._injector.apply(raw_batch)

        # Keep ground-truth labels strictly isolated for post-hoc evaluation metrics.
        eval_labels = (
            df_batch["label"].to_numpy(dtype=np.int64, copy=True)
            if "label" in df_batch.columns
            else np.zeros(len(df_batch), dtype=np.int64)
        )
        attack_cats = (
            [str(c) for c in df_batch["attack_cat"].tolist()]
            if "attack_cat" in df_batch.columns
            else ["Normal"] * len(df_batch)
        )
        flow_indices = np.arange(start_idx, end_idx, dtype=np.int64)
        item_ids = [f"t{self._tick}-f{int(fi)}" for fi in flow_indices]

        # Unsupervised inference path (never touches eval_labels).
        transformed = self._preprocessor.transform_batch(df_batch)
        twin_res = self._twin.predict_and_residuals(transformed.context, transformed.telemetry)
        feature_matrix = np.hstack([transformed.telemetry, twin_res.residuals])
        topo_res = self._topology.score_batch(
            feature_matrix,
            residual_norms=twin_res.residual_norms,
        )

        meta_features = np.hstack(
            [
                topo_res.pca_coords,
                twin_res.residual_norms[:, None],
                topo_res.quantization_errors[:, None],
                topo_res.u_matrix_values[:, None],
                topo_res.dbscan_outliers[:, None].astype(np.float64),
                topo_res.unsupervised_scores[:, None],
            ]
        )
        hybrid_scores = self._learner.score_hybrid(meta_features, topo_res.unsupervised_scores)

        # Compute top-3 deviations for the top-10 ranked alerts (plus any escape-hatch hits).
        rank_scores = np.maximum(hybrid_scores, topo_res.unsupervised_scores)
        top_alert_indices = [
            int(i) for i in np.argsort(rank_scores)[::-1][: min(10, len(rank_scores))]
        ]
        escape_mask = topo_res.unsupervised_scores >= self.unsup_escape_threshold
        escape_indices = [int(i) for i in np.flatnonzero(escape_mask)]
        dev_indices = sorted(set(top_alert_indices) | set(escape_indices))
        top_devs = self._twin.compute_top_deviations(twin_res.residuals, dev_indices, top_k=3)

        newly_enqueued = self._learner.enqueue_candidates(
            tick=self._tick,
            flow_indices=flow_indices,
            meta_features=meta_features,
            unsupervised_scores=topo_res.unsupervised_scores,
            hybrid_scores=hybrid_scores,
            residual_norms=twin_res.residual_norms,
            dbscan_outliers=topo_res.dbscan_outliers,
            bmu_coords=topo_res.bmu_coords,
            attack_cats=attack_cats,
            top_deviations_fn=lambda idxs: self._twin.compute_top_deviations(
                twin_res.residuals, idxs, top_k=3
            ),
        )

        # Buffer low-score flows (unsupervised only) for bounded post-drift adaptation.
        low_mask = topo_res.unsupervised_scores < self.normal_buffer_threshold
        for i in np.flatnonzero(low_mask):
            self._normal_ctx_buf.append(transformed.context[i].copy())
            self._normal_tgt_buf.append(transformed.telemetry[i].copy())
            self._normal_feat_buf.append(feature_matrix[i].copy())

        # Use unbounded mean residual norm so strong shifts never saturate before ADWIN/KSWIN.
        mean_residual_norm = float(np.mean(twin_res.residual_norms))
        residual_shift_ratio = float(
            mean_residual_norm / max(self._warmup_residual_mean, 1e-6)
        )
        drift_update = self._drift.update(mean_residual_norm, tick=self._tick)

        adaptation_applied = False
        adaptation_skipped_reason: str | None = None
        if drift_update.drift_detected:
            if not self.enable_adaptation:
                adaptation_skipped_reason = "adaptation_disabled"
            elif len(self._normal_ctx_buf) >= self.min_normal_adapt_count:
                ctx_arr = np.vstack(list(self._normal_ctx_buf))
                tgt_arr = np.vstack(list(self._normal_tgt_buf))
                feat_arr = np.vstack(list(self._normal_feat_buf))
                twin_ok = self._twin.adapt(ctx_arr, tgt_arr, blend_alpha=0.35)
                topo_ok = self._topology.adapt(feat_arr)
                adaptation_applied = bool(twin_ok or topo_ok)
            else:
                adaptation_skipped_reason = "insufficient_low_score_flows"

            self._drift_events.append(
                {
                    "tick": self._tick,
                    "detector": drift_update.detector,
                    "metric_value": round(drift_update.metric_value, 4),
                    "magnitude": round(drift_update.magnitude, 4),
                    "adaptation_applied": adaptation_applied,
                    "adaptation_skipped_reason": adaptation_skipped_reason,
                }
            )

        # Post-hoc rolling telemetry metrics (strictly evaluation-only).
        alerts = (hybrid_scores >= self.alert_threshold) | (
            topo_res.unsupervised_scores >= self.unsup_escape_threshold
        )
        alert_count = int(np.sum(alerts))
        self._total_alerts += alert_count

        negatives = eval_labels == 0
        fp_count = int(np.sum(alerts & negatives))
        neg_count = int(np.sum(negatives))

        self._recent_fp.append(fp_count)
        self._recent_neg.append(neg_count)
        self._recent_alerts.append(alert_count)
        self._recent_counts.append(len(df_batch))
        self._recent_eval_batches.append(
            (
                item_ids,
                meta_features.copy(),
                topo_res.unsupervised_scores.copy(),
                eval_labels.copy(),
            )
        )

        denom_neg = sum(self._recent_neg)
        rolling_fpr = float(sum(self._recent_fp) / denom_neg) if denom_neg > 0 else 0.0
        denom_all = sum(self._recent_counts)
        anomaly_rate = float(sum(self._recent_alerts) / denom_all) if denom_all > 0 else 0.0

        latency_ms = (time.perf_counter() - t0) * 1000.0
        metrics = RollingMetrics(
            rolling_fpr=rolling_fpr,
            anomaly_rate=anomaly_rate,
            alert_count=alert_count,
            total_alerts=self._total_alerts,
            labeled_count=self._learner.labeled_count,
            pending_count=self._learner.pending_count,
            budget_utilization=self._learner.budget_utilization,
            rf_active=self._learner.rf_active,
            rf_version=self._learner.rf_version,
            latency_ms=latency_ms,
        )

        result = TickResult(
            tick=self._tick,
            start_index=start_idx,
            end_index=end_idx,
            batch_size=len(df_batch),
            drift_injected=drift_injected,
            drift_mode=active_mode,
            drift_update=drift_update,
            adaptation_applied=adaptation_applied,
            adaptation_skipped_reason=adaptation_skipped_reason,
            mean_residual_norm=mean_residual_norm,
            residual_shift_ratio=residual_shift_ratio,
            mean_unsupervised_score=float(np.mean(topo_res.unsupervised_scores)),
            mean_hybrid_score=float(np.mean(hybrid_scores)),
            dbscan_outlier_count=int(np.sum(topo_res.dbscan_outliers)),
            u_matrix=topo_res.u_matrix,
            bmu_hit_grid=topo_res.bmu_hit_grid,
            bmu_anomaly_grid=topo_res.bmu_anomaly_grid,
            unsupervised_scores=topo_res.unsupervised_scores,
            hybrid_scores=hybrid_scores,
            residual_norms=twin_res.residual_norms,
            dbscan_outliers=topo_res.dbscan_outliers,
            bmu_coords=topo_res.bmu_coords,
            top_deviations=top_devs,
            newly_enqueued=newly_enqueued,
            metrics=metrics,
        )
        self._last_result = result
        return result

    def get_snapshot(self) -> dict[str, Any]:
        """Return a JSON-friendly snapshot of the current engine state."""
        pending = [
            {
                **asdict(item),
                "bmu": list(item.bmu),
                "top_deviations": [asdict(d) for d in item.top_deviations],
            }
            for item in self._learner.list_pending()
        ]
        last_metrics = asdict(self._last_result.metrics) if self._last_result is not None else None
        return {
            "initialized": self._initialized,
            "tick": self._tick,
            "cursor": self._cursor,
            "total_rows": self.total_rows,
            "has_more": self.has_more,
            "detector": self.detector_name,
            "sampling_strategy": self.sampling_strategy,
            "twin_adaptations": self._twin.adaptation_count,
            "topology_adaptations": self._topology.adaptation_count,
            "dbscan_window_length": self._topology.window_length,
            "warmup_mean_r2": round(self._twin.warmup_mean_r2, 4),
            "warmup_residual_mean": round(self._warmup_residual_mean, 4),
            "drift_events": list(self._drift_events),
            "pending_queue": pending,
            "metrics": last_metrics,
            "drift_injector": {
                "active": self._injector.is_active,
                "mode": self._injector.mode,
                "remaining_ticks": self._injector.remaining_ticks,
            },
        }
