"""Unit tests for BehavioralTwin residual modeling and smooth adaptation."""

from __future__ import annotations

import numpy as np
from src.engine.behavioral_twin import BehavioralTwin
from src.engine.preprocessor import TELEMETRY_TARGET_COLS


def test_behavioral_twin_residuals_and_top_deviations() -> None:
    rng = np.random.default_rng(42)
    n_ctx = 6
    n_tgt = len(TELEMETRY_TARGET_COLS)
    true_w = rng.normal(0.0, 0.8, size=(n_tgt, n_ctx))

    x_warm = rng.normal(0.0, 1.0, size=(300, n_ctx))
    y_warm = x_warm @ true_w.T + rng.normal(0.0, 0.05, size=(300, n_tgt))

    twin = BehavioralTwin(alpha=1.0).fit_warmup(x_warm, y_warm)

    x_test = rng.normal(0.0, 1.0, size=(10, n_ctx))
    y_test = x_test @ true_w.T
    # Inject a strong deviation on row 3 across specific telemetry features.
    y_test[3, 1] += 12.0  # sbytes
    y_test[3, 3] -= 8.0  # rate
    y_test[3, 4] += 5.0  # sload

    res = twin.predict_and_residuals(x_test, y_test, top_k_indices=[0, 3], top_k=3)
    assert res.predicted.shape == (10, n_tgt)
    assert res.residuals.shape == (10, n_tgt)
    assert res.residual_norms.shape == (10,)
    assert res.residual_norms[3] > res.residual_norms[0] * 10.0

    row3_devs = res.top_deviations[3]
    assert len(row3_devs) == 3
    assert row3_devs[0].feature == "sbytes"
    assert row3_devs[0].residual > 10.0
    assert row3_devs[1].feature == "rate"
    assert row3_devs[1].residual < -6.0
    assert row3_devs[2].feature == "sload"


def test_behavioral_twin_smooth_adaptation() -> None:
    rng = np.random.default_rng(99)
    n_ctx = 5
    n_tgt = len(TELEMETRY_TARGET_COLS)
    true_w = rng.normal(0.0, 0.5, size=(n_tgt, n_ctx))

    x_warm = rng.normal(0.0, 1.0, size=(200, n_ctx))
    y_warm = x_warm @ true_w.T + rng.normal(0.0, 0.05, size=(200, n_tgt))

    twin = BehavioralTwin(alpha=1.0).fit_warmup(x_warm, y_warm)
    orig_intercept = twin.intercept_.copy()
    assert orig_intercept is not None

    # Introduce a benign constant shift across telemetry targets.
    shift = np.full(n_tgt, 4.0)
    x_shift = rng.normal(0.0, 1.0, size=(80, n_ctx))
    y_shift = x_shift @ true_w.T + shift

    before_norm = float(np.mean(twin.predict_and_residuals(x_shift, y_shift).residual_norms))
    adapted = twin.adapt(x_shift, y_shift, blend_alpha=0.35)
    assert adapted is True
    assert twin.adaptation_count == 1

    # Smooth blend must move partway toward the shift without full replacement.
    after_intercept = twin.intercept_
    assert after_intercept is not None
    assert float(np.mean(after_intercept - orig_intercept)) > 0.5
    assert float(np.mean(after_intercept - orig_intercept)) < 3.5

    after_norm = float(np.mean(twin.predict_and_residuals(x_shift, y_shift).residual_norms))
    assert after_norm < before_norm
