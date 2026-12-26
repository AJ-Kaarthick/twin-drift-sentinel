"""Unit tests for TopologyStage (PCA, MiniSom U-Matrix, bounded DBSCAN)."""

from __future__ import annotations

import numpy as np
from src.engine.topology_stage import TopologyStage


def test_topology_stage_shapes_window_bound_and_score_calibration() -> None:
    rng = np.random.default_rng(42)
    x_warm = rng.normal(0.0, 1.0, size=(250, 16))

    stage = TopologyStage(
        grid_size=12,
        max_pca_components=8,
        dbscan_window_size=120,
        som_warmup_iterations=250,
        random_seed=42,
    ).fit_warmup(x_warm)

    assert stage.n_pca_components_ == 8
    assert 0.25 <= stage.eps_ <= 10.0
    assert stage.window_length == 120

    # Score several batches to verify window remains strictly bounded.
    for _ in range(4):
        batch = rng.normal(0.0, 1.0, size=(40, 16))
        res = stage.score_batch(batch)
        assert stage.window_length == 120
        assert res.pca_coords.shape == (40, 8)
        assert len(res.bmu_coords) == 40
        assert res.quantization_errors.shape == (40,)
        assert res.u_matrix_values.shape == (40,)
        assert res.dbscan_outliers.shape == (40,)
        assert res.u_matrix.shape == (12, 12)
        assert res.bmu_hit_grid.shape == (12, 12)
        assert res.bmu_anomaly_grid.shape == (12, 12)
        assert int(np.sum(res.bmu_hit_grid)) == 40
        assert np.all((res.unsupervised_scores >= 0.0) & (res.unsupervised_scores <= 1.0))

    # Scattered extreme outliers should score much higher and trigger DBSCAN outliers (-1).
    normal_batch = rng.normal(0.0, 1.0, size=(25, 16))
    anom_batch = rng.normal(8.0, 4.5, size=(25, 16))
    normal_res = stage.score_batch(normal_batch)
    anom_res = stage.score_batch(anom_batch)

    assert float(np.mean(anom_res.unsupervised_scores)) > float(
        np.mean(normal_res.unsupervised_scores)
    )
    assert int(np.sum(anom_res.dbscan_outliers)) > 0

    # Lightweight adaptation on normal vectors succeeds cleanly.
    assert stage.adapt(normal_batch, num_iterations=40, learning_rate=0.1) is True
    assert stage.adaptation_count == 1
