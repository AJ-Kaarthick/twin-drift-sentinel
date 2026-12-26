"""Unit tests for DriftDetector (ADWIN & KSWIN detection + cooldown)."""

from __future__ import annotations

import numpy as np
import pytest
from src.engine.drift_detector import DriftDetector


@pytest.mark.parametrize("detector_name", ["adwin", "kswin"])
def test_drift_detector_detects_shift_and_enforces_cooldown(detector_name: str) -> None:
    rng = np.random.default_rng(123)
    det = DriftDetector(
        detector=detector_name,  # type: ignore[arg-type]
        cooldown_ticks=5,
        baseline_window_size=50,
        adwin_delta=0.002,
        kswin_alpha=0.005,
        kswin_window_size=40,
        kswin_stat_size=15,
        seed=42,
    )

    # Stable phase.
    stable_vals = rng.normal(0.15, 0.02, size=35)
    for t, v in enumerate(stable_vals, start=1):
        upd = det.update(float(v), tick=t)
        assert upd.detector == detector_name

    # Clear distribution shift phase.
    shifted_vals = rng.normal(0.85, 0.03, size=60)
    drift_ticks: list[int] = []
    cooldown_seen = False

    for offset, v in enumerate(shifted_vals, start=36):
        upd = det.update(float(v), tick=offset)
        if upd.drift_detected:
            assert upd.state == "drifting"
            assert upd.cooldown_remaining == 5
            drift_ticks.append(offset)
        if 0 < upd.cooldown_remaining < 5:
            cooldown_seen = True

    assert len(drift_ticks) >= 1, f"{detector_name} failed to detect synthetic mean shift."
    assert cooldown_seen is True

    # Ensure consecutive drift triggers respect the 5-tick cooldown window.
    for prev_t, next_t in zip(drift_ticks, drift_ticks[1:], strict=False):
        assert next_t - prev_t > 5
