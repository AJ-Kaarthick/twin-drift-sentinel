"""Unit tests for ActiveLearner token-bucket budget, sampling, and RF refinement."""

from __future__ import annotations

import numpy as np
from src.engine.active_learner import ActiveLearner


def test_active_learner_budget_invariant_and_rf_transition() -> None:
    learner = ActiveLearner(
        budget_ratio=0.01,
        max_queue_size=200,
        sampling_strategy="uncertainty",
        min_labels_for_rf=10,
        random_seed=42,
    )

    rng = np.random.default_rng(7)
    total_enqueued = 0
    total_flows = 0

    for tick in range(1, 31):
        batch_size = 50
        total_flows += batch_size
        # Place one flow right on the 0.5 boundary to test uncertainty selection.
        unsupervised = rng.uniform(0.05, 0.20, size=batch_size)
        unsupervised[17] = 0.50
        meta = rng.normal(0.0, 1.0, size=(batch_size, 13))
        meta[17, 0] += 3.0  # Distinguishable feature pattern.
        flow_indices = np.arange((tick - 1) * batch_size, tick * batch_size, dtype=np.int64)
        added = learner.enqueue_candidates(
            tick=tick,
            flow_indices=flow_indices,
            meta_features=meta,
            unsupervised_scores=unsupervised,
            hybrid_scores=unsupervised,
            residual_norms=rng.uniform(0.1, 2.0, size=batch_size),
            dbscan_outliers=np.zeros(batch_size, dtype=bool),
            bmu_coords=[(i % 12, i % 12) for i in range(batch_size)],
            attack_cats=["Normal"] * batch_size,
        )
        total_enqueued += len(added)
        # Strict 1% budget invariant: never exceed floor(total_flows * 0.01).
        assert total_enqueued <= int(total_flows * 0.01)
        if added:
            assert added[0].flow_index == int(flow_indices[17])
            assert np.isclose(added[0].uncertainty, 1.0)

    # 30 ticks * 50 flows * 0.01 = 15 enqueued items.
    assert total_enqueued == 15
    assert learner.rf_active is False
    assert learner.rf_version == 0

    pending = learner.list_pending()
    assert len(pending) == 15

    # Submit 9 mixed labels -> still cold start.
    for i, item in enumerate(pending[:9]):
        lbl = "attack" if i % 2 == 0 else "normal"
        res = learner.submit_label(item.id, lbl)  # type: ignore[arg-type]
        assert res["rf_active"] is False
        assert res["rf_version"] == 0

    # 10th label activates RF and increments rf_version.
    res10 = learner.submit_label(pending[9].id, "normal")
    assert res10["rf_active"] is True
    assert res10["rf_version"] == 1
    assert res10["rf_retrained"] is True

    # 11th label retrains and increments version again.
    res11 = learner.submit_label(pending[10].id, "attack")
    assert res11["rf_version"] == 2
    assert res11["blend_weight"] > 0.0

    # Hybrid scoring differs from pure unsupervised once RF is active.
    probe_meta = rng.normal(0.0, 1.0, size=(10, 13))
    probe_unsup = np.full(10, 0.30)
    hybrid = learner.score_hybrid(probe_meta, probe_unsup)
    assert np.all((hybrid >= 0.0) & (hybrid <= 1.0))
    assert not np.allclose(hybrid, probe_unsup)


def test_active_learner_random_sampling_strategy() -> None:
    learner = ActiveLearner(
        budget_ratio=0.02,
        sampling_strategy="random",
        random_seed=99,
    )
    meta = np.zeros((50, 13))
    unsup = np.full(50, 0.1)
    unsup[0] = 0.5  # Highest uncertainty, should NOT always be picked first in random mode.
    picks: list[int] = []
    for tick in range(1, 11):
        added = learner.enqueue_candidates(
            tick=tick,
            flow_indices=np.arange(50, dtype=np.int64),
            meta_features=meta,
            unsupervised_scores=unsup,
            hybrid_scores=unsup,
            residual_norms=np.ones(50),
            dbscan_outliers=np.zeros(50, dtype=bool),
            bmu_coords=[(0, 0)] * 50,
            attack_cats=["Normal"] * 50,
        )
        picks.extend(item.flow_index for item in added)

    assert len(picks) == 10
    assert len(set(picks)) > 1
    assert not all(p == 0 for p in picks)


def test_active_learner_escape_hatch_preserves_unseen_attack_recall() -> None:
    learner = ActiveLearner(
        budget_ratio=1.0,
        min_labels_for_rf=10,
        unsup_escape_threshold=0.85,
        random_seed=42,
    )
    rng = np.random.default_rng(7)
    # Train RF on cluster A attacks (x[0] ~ +3) vs normal (x[0] ~ 0).
    for tick in range(1, 3):
        x_norm = rng.normal(0.0, 0.2, size=(20, 13))
        x_atk = rng.normal(0.0, 0.2, size=(20, 13))
        x_atk[:, 0] += 3.0
        meta = np.vstack([x_norm, x_atk])
        unsup = np.concatenate([np.full(20, 0.2), np.full(20, 0.9)])
        added = learner.enqueue_candidates(
            tick=tick,
            flow_indices=np.arange(tick * 100, tick * 100 + 40, dtype=np.int64),
            meta_features=meta,
            unsupervised_scores=unsup,
            hybrid_scores=unsup,
            residual_norms=np.ones(40),
            dbscan_outliers=np.zeros(40, dtype=bool),
            bmu_coords=[(0, 0)] * 40,
            attack_cats=["Normal"] * 20 + ["Exploits"] * 20,
        )
        for item in added:
            learner.submit_label(item.id, "attack" if item.attack_cat == "Exploits" else "normal")

    assert learner.rf_active is True

    # Unseen attack pattern sits in normal RF region (RF prob ~ 0) but high unsup score (>=0.85).
    unseen_meta = rng.normal(0.0, 0.1, size=(10, 13))
    unseen_unsup = np.full(10, 0.95)
    hybrid = learner.score_hybrid(unseen_meta, unseen_unsup)

    # Escape hatch guarantees zero recall collapse vs pure unsupervised detector.
    assert np.all(hybrid >= 0.95)
    unsup_recall = float(np.mean(unseen_unsup >= 0.5))
    hybrid_recall = float(np.mean(hybrid >= 0.5))
    assert hybrid_recall >= unsup_recall


def test_active_learner_evicts_lowest_uncertainty_when_queue_full() -> None:
    learner = ActiveLearner(
        budget_ratio=1.0,
        max_queue_size=5,
        sampling_strategy="uncertainty",
        random_seed=42,
    )
    meta = np.zeros((5, 13))
    low_unsup = np.full(5, 0.10)  # uncertainty = 0.20
    learner.enqueue_candidates(
        tick=1,
        flow_indices=np.arange(5, dtype=np.int64),
        meta_features=meta,
        unsupervised_scores=low_unsup,
        hybrid_scores=low_unsup,
        residual_norms=np.ones(5),
        dbscan_outliers=np.zeros(5, dtype=bool),
        bmu_coords=[(0, 0)] * 5,
        attack_cats=["Normal"] * 5,
    )
    assert learner.pending_count == 5

    # Higher-uncertainty candidate (0.50 -> uncertainty=1.0) must evict a 0.20 item.
    added = learner.enqueue_candidates(
        tick=2,
        flow_indices=np.array([99], dtype=np.int64),
        meta_features=np.zeros((1, 13)),
        unsupervised_scores=np.array([0.50]),
        hybrid_scores=np.array([0.50]),
        residual_norms=np.array([2.0]),
        dbscan_outliers=np.array([True]),
        bmu_coords=[(2, 2)],
        attack_cats=["Normal"],
    )
    assert len(added) == 1
    assert learner.pending_count == 5
    assert learner.list_pending()[0].id == "t2-f99"

