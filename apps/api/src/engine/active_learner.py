"""Active learning triage queue with strict token-bucket budget and hybrid RF scorer."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np
from sklearn.ensemble import RandomForestClassifier

from src.engine.behavioral_twin import FeatureDeviation

SamplingStrategy = Literal["uncertainty", "random"]
TriageLabel = Literal["attack", "normal"]


@dataclass(frozen=True)
class TriageCandidate:
    """An uncertain flow enqueued for analyst inspection under the label budget."""

    id: str
    tick: int
    flow_index: int
    uncertainty: float
    unsupervised_score: float
    hybrid_score: float
    residual_norm: float
    dbscan_outlier: bool
    bmu: tuple[int, int]
    attack_cat: str
    top_deviations: list[FeatureDeviation]


@dataclass(frozen=True)
class _QueuedEntry:
    candidate: TriageCandidate
    meta_features: np.ndarray


class ActiveLearner:
    """Manages budgeted human-in-the-loop triage and incremental Random Forest refinement."""

    def __init__(
        self,
        *,
        budget_ratio: float = 0.01,
        max_queue_size: int = 200,
        sampling_strategy: SamplingStrategy = "uncertainty",
        min_labels_for_rf: int = 10,
        unsup_escape_threshold: float = 0.85,
        random_seed: int = 42,
    ) -> None:
        if not (0.0 < budget_ratio <= 1.0):
            raise ValueError("budget_ratio must be in (0, 1].")
        if sampling_strategy not in ("uncertainty", "random"):
            raise ValueError("sampling_strategy must be 'uncertainty' or 'random'.")
        if not (0.0 < unsup_escape_threshold <= 1.0):
            raise ValueError("unsup_escape_threshold must be in (0, 1].")

        self.budget_ratio = float(budget_ratio)
        self.max_queue_size = int(max_queue_size)
        self.sampling_strategy: SamplingStrategy = sampling_strategy
        self.min_labels_for_rf = int(min_labels_for_rf)
        self.unsup_escape_threshold = float(unsup_escape_threshold)
        self.random_seed = int(random_seed)
        self._rng = np.random.default_rng(self.random_seed)

        self._tokens: float = 0.0
        self._pending: dict[str, _QueuedEntry] = {}
        self._labeled_x: list[np.ndarray] = []
        self._labeled_y: list[int] = []
        self._rf: RandomForestClassifier | None = None
        self.rf_version: int = 0
        self.total_flows_seen: int = 0
        self.total_enqueued: int = 0

    @property
    def labeled_count(self) -> int:
        return len(self._labeled_y)

    @property
    def rf_active(self) -> bool:
        return self._rf is not None

    @property
    def pending_count(self) -> int:
        return len(self._pending)

    @property
    def tokens_available(self) -> float:
        return self._tokens

    @property
    def budget_utilization(self) -> float:
        """Ratio of enqueued triage requests to total allowed budget."""
        allowed = self.total_flows_seen * self.budget_ratio
        if allowed <= 0.0:
            return 0.0
        return float(min(1.0, self.total_enqueued / allowed))

    @property
    def blend_weight(self) -> float:
        if not self.rf_active:
            return 0.0
        return float(min(0.65, self.labeled_count / 40.0))

    def reset(self) -> None:
        self._rng = np.random.default_rng(self.random_seed)
        self._tokens = 0.0
        self._pending.clear()
        self._labeled_x.clear()
        self._labeled_y.clear()
        self._rf = None
        self.rf_version = 0
        self.total_flows_seen = 0
        self.total_enqueued = 0

    def list_pending(self) -> list[TriageCandidate]:
        """Return queued candidates ordered by descending uncertainty."""
        items = [entry.candidate for entry in self._pending.values()]
        items.sort(key=lambda c: c.uncertainty, reverse=True)
        return items

    def compute_uncertainty(
        self,
        meta_features: np.ndarray,
        unsupervised_scores: np.ndarray,
    ) -> np.ndarray:
        """Compute [0, 1] uncertainty (1.0 at the 0.5 decision boundary)."""
        if self._rf is not None:
            probs = self._rf.predict_proba(meta_features)[:, 1]
            return np.clip(1.0 - 2.0 * np.abs(probs - 0.5), 0.0, 1.0).astype(np.float64)
        return np.clip(1.0 - 2.0 * np.abs(unsupervised_scores - 0.5), 0.0, 1.0).astype(np.float64)

    def score_hybrid(
        self,
        meta_features: np.ndarray,
        unsupervised_scores: np.ndarray,
    ) -> np.ndarray:
        """Blend unsupervised scores with RF probability, preserving extreme unsup alerts."""
        base = np.asarray(unsupervised_scores, dtype=np.float64)
        if self._rf is None:
            return base
        rf_probs = self._rf.predict_proba(meta_features)[:, 1]
        w = self.blend_weight
        blended = np.clip((1.0 - w) * base + w * rf_probs, 0.0, 1.0)
        # Escape hatch: never let RF suppress extreme unsupervised detections.
        escaped = np.where(
            base >= self.unsup_escape_threshold,
            np.maximum(blended, base),
            blended,
        )
        return escaped.astype(np.float64)

    def enqueue_candidates(
        self,
        *,
        tick: int,
        flow_indices: np.ndarray,
        meta_features: np.ndarray,
        unsupervised_scores: np.ndarray,
        hybrid_scores: np.ndarray,
        residual_norms: np.ndarray,
        dbscan_outliers: np.ndarray,
        bmu_coords: list[tuple[int, int]],
        attack_cats: list[str],
        top_deviations_fn: object | None = None,
    ) -> list[TriageCandidate]:
        """Replenish token bucket and enqueue up to int(tokens) flows from current batch."""
        batch_size = int(meta_features.shape[0])
        self.total_flows_seen += batch_size
        self._tokens += batch_size * self.budget_ratio

        allowance = min(int(self._tokens), batch_size)
        if allowance <= 0:
            return []

        uncertainties = self.compute_uncertainty(meta_features, unsupervised_scores)
        if self.sampling_strategy == "uncertainty":
            selected = np.argsort(uncertainties)[::-1][:allowance]
        else:
            selected = self._rng.choice(batch_size, size=allowance, replace=False)

        dev_map: dict[int, list[FeatureDeviation]] = {}
        if callable(top_deviations_fn):
            dev_map = top_deviations_fn([int(i) for i in selected])

        added: list[TriageCandidate] = []
        for idx in selected:
            row_idx = int(idx)
            flow_idx = int(flow_indices[row_idx])
            item_id = f"t{tick}-f{flow_idx}"
            if item_id in self._pending:
                continue
            cand = TriageCandidate(
                id=item_id,
                tick=int(tick),
                flow_index=flow_idx,
                uncertainty=float(uncertainties[row_idx]),
                unsupervised_score=float(unsupervised_scores[row_idx]),
                hybrid_score=float(hybrid_scores[row_idx]),
                residual_norm=float(residual_norms[row_idx]),
                dbscan_outlier=bool(dbscan_outliers[row_idx]),
                bmu=bmu_coords[row_idx],
                attack_cat=str(attack_cats[row_idx]),
                top_deviations=dev_map.get(row_idx, []),
            )
            if len(self._pending) >= self.max_queue_size:
                # Evict lowest-uncertainty pending entry only if new candidate is more uncertain.
                min_id, min_entry = min(
                    self._pending.items(),
                    key=lambda kv: kv[1].candidate.uncertainty,
                )
                if cand.uncertainty <= min_entry.candidate.uncertainty:
                    continue
                del self._pending[min_id]

            self._pending[item_id] = _QueuedEntry(
                candidate=cand,
                meta_features=meta_features[row_idx].copy(),
            )
            added.append(cand)

        self._tokens = max(0.0, self._tokens - len(added))
        self.total_enqueued += len(added)
        return added

    def _retrain_rf(self) -> None:
        if len(self._labeled_y) < self.min_labels_for_rf:
            return
        unique_classes = set(self._labeled_y)
        if len(unique_classes) < 2:
            return

        x_arr = np.vstack(self._labeled_x)
        y_arr = np.asarray(self._labeled_y, dtype=np.int64)
        clf = RandomForestClassifier(
            n_estimators=60,
            max_depth=8,
            class_weight="balanced",
            random_state=self.random_seed,
        )
        clf.fit(x_arr, y_arr)
        self._rf = clf
        self.rf_version += 1

    def submit_label(self, item_id: str, label: TriageLabel) -> dict[str, object]:
        """Record an analyst label for a pending triage item and retrain RF when eligible."""
        if label not in ("attack", "normal"):
            raise ValueError(f"Invalid label '{label}'. Expected 'attack' or 'normal'.")
        entry = self._pending.pop(item_id, None)
        if entry is None:
            raise KeyError(f"Triage item '{item_id}' not found in pending queue.")

        y_val = 1 if label == "attack" else 0
        self._labeled_x.append(entry.meta_features)
        self._labeled_y.append(y_val)
        prev_version = self.rf_version
        self._retrain_rf()

        cand = entry.candidate
        return {
            "id": cand.id,
            "tick": cand.tick,
            "flow_index": cand.flow_index,
            "label": label,
            "uncertainty": cand.uncertainty,
            "unsupervised_score": cand.unsupervised_score,
            "labeled_count": self.labeled_count,
            "rf_active": self.rf_active,
            "rf_version": self.rf_version,
            "rf_retrained": self.rf_version > prev_version,
            "blend_weight": self.blend_weight,
        }
