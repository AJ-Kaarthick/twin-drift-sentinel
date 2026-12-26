"""Streaming drift detection wrapper around River ADWIN and KSWIN with cooldown."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Literal

import numpy as np
from river.drift import ADWIN, KSWIN

DetectorName = Literal["adwin", "kswin"]
DriftState = Literal["stable", "warning", "drifting"]


@dataclass(frozen=True)
class DriftUpdate:
    """Result of updating the drift detector on a single tick metric."""

    state: DriftState
    drift_detected: bool
    detector: str
    metric_value: float
    baseline_mean: float
    magnitude: float
    cooldown_remaining: int


class DriftDetector:
    """Monitors batch-level drift metrics with bounded baseline tracking and cooldown."""

    def __init__(
        self,
        *,
        detector: DetectorName = "adwin",
        cooldown_ticks: int = 5,
        baseline_window_size: int = 50,
        adwin_delta: float = 0.002,
        kswin_alpha: float = 0.005,
        kswin_window_size: int = 50,
        kswin_stat_size: int = 20,
        seed: int = 42,
    ) -> None:
        if detector not in ("adwin", "kswin"):
            raise ValueError(f"Unsupported detector '{detector}'. Expected 'adwin' or 'kswin'.")

        self.detector_name: DetectorName = detector
        self.cooldown_ticks = max(0, int(cooldown_ticks))
        self.baseline_window_size = int(baseline_window_size)
        self._adwin_delta = float(adwin_delta)
        self._kswin_alpha = float(kswin_alpha)
        self._kswin_window_size = int(kswin_window_size)
        self._kswin_stat_size = int(kswin_stat_size)
        self._seed = int(seed)

        self._baseline: deque[float] = deque(maxlen=self.baseline_window_size)
        self._cooldown_remaining = 0
        self._detector = self._build_detector()

    def _build_detector(self) -> ADWIN | KSWIN:
        if self.detector_name == "adwin":
            return ADWIN(
                delta=self._adwin_delta,
                clock=1,
                min_window_length=5,
                grace_period=10,
            )
        return KSWIN(
            alpha=self._kswin_alpha,
            window_size=self._kswin_window_size,
            stat_size=self._kswin_stat_size,
            seed=self._seed,
        )

    def reset(self) -> None:
        """Reset detector internals, rolling baseline, and cooldown."""
        self._baseline.clear()
        self._cooldown_remaining = 0
        self._detector = self._build_detector()

    def update(self, metric_value: float, tick: int) -> DriftUpdate:
        """Consume one tick's scalar drift metric and report stability/drift state."""
        del tick  # Reserved for auditability and consistent call signature.
        val = float(metric_value)

        if len(self._baseline) > 0:
            arr = np.fromiter(self._baseline, dtype=np.float64, count=len(self._baseline))
            baseline_mean = float(np.mean(arr))
            baseline_std = float(np.std(arr))
        else:
            baseline_mean = val
            baseline_std = 0.0

        magnitude = abs(val - baseline_mean)

        self._detector.update(val)
        raw_drift = bool(self._detector.drift_detected)

        drift_detected = False
        if self._cooldown_remaining > 0:
            self._cooldown_remaining -= 1
            state: DriftState = "warning" if magnitude > max(0.15, 2.0 * baseline_std) else "stable"
        elif raw_drift:
            drift_detected = True
            state = "drifting"
            self._cooldown_remaining = self.cooldown_ticks
        elif len(self._baseline) >= 10 and magnitude > max(0.15, 2.5 * baseline_std):
            state = "warning"
        else:
            state = "stable"

        # Record metric after baseline comparison so sudden jumps are measured cleanly.
        self._baseline.append(val)

        return DriftUpdate(
            state=state,
            drift_detected=drift_detected,
            detector=self.detector_name,
            metric_value=val,
            baseline_mean=baseline_mean,
            magnitude=magnitude,
            cooldown_remaining=self._cooldown_remaining,
        )
