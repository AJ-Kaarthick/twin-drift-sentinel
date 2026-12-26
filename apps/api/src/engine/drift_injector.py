"""Stateful drift injection controller for stress-testing detection and adaptation."""

from __future__ import annotations

from typing import Literal

import numpy as np
import pandas as pd

DriftMode = Literal["load_surge", "covariate", "novel_attack"]

LOAD_SURGE_COLS = ("sbytes", "dbytes", "rate", "sload", "dload", "spkts", "dpkts")
COVARIATE_COLS = ("dur", "sbytes", "dbytes", "rate", "sload", "dload", "spkts", "dpkts")


class DriftInjector:
    """Applies controlled synthetic perturbations to outgoing stream batches."""

    def __init__(self, *, random_seed: int = 42) -> None:
        self._rng = np.random.default_rng(random_seed)
        self.mode: DriftMode | None = None
        self.magnitude: float = 1.0
        self.remaining_ticks: int = 0

    @property
    def is_active(self) -> bool:
        return self.mode is not None and self.remaining_ticks > 0

    def trigger(
        self,
        mode: DriftMode,
        *,
        magnitude: float = 2.5,
        duration_ticks: int = 20,
    ) -> None:
        """Activate a drift injection scenario for the specified number of ticks."""
        if mode not in ("load_surge", "covariate", "novel_attack"):
            raise ValueError(f"Unsupported drift mode '{mode}'.")
        if magnitude <= 0.0:
            raise ValueError("magnitude must be positive.")
        if duration_ticks <= 0:
            raise ValueError("duration_ticks must be positive.")

        self.mode = mode
        self.magnitude = float(magnitude)
        self.remaining_ticks = int(duration_ticks)

    def reset(self) -> None:
        """Clear any active drift scenario."""
        self.mode = None
        self.magnitude = 1.0
        self.remaining_ticks = 0

    def apply(self, df_batch: pd.DataFrame) -> tuple[pd.DataFrame, bool]:
        """Apply the active drift scenario to a copy of df_batch and advance remaining ticks."""
        batch = df_batch.copy()
        if not self.is_active or self.mode is None:
            return batch, False

        mode = self.mode
        mag = self.magnitude

        if mode == "load_surge":
            normal_mask = (batch["label"] == 0).to_numpy()
            if np.any(normal_mask):
                for col in LOAD_SURGE_COLS:
                    if col in batch.columns:
                        vals = batch[col].to_numpy(dtype=np.float64, copy=True)
                        vals[normal_mask] = vals[normal_mask] * mag
                        batch[col] = vals
        elif mode == "covariate":
            scale = max(1.5, mag)
            shift_base = mag * 150.0
            for col in COVARIATE_COLS:
                if col in batch.columns:
                    vals = batch[col].to_numpy(dtype=np.float64, copy=True)
                    batch[col] = np.clip(vals * scale + shift_base, 0.0, None)
        elif mode == "novel_attack":
            n = len(batch)
            if n > 0:
                inject_count = max(1, int(round(0.4 * n)))
                positions = self._rng.choice(n, size=inject_count, replace=False)
                for col in ("sbytes", "spkts", "rate", "sload"):
                    if col in batch.columns:
                        vals = batch[col].to_numpy(dtype=np.float64, copy=True)
                        vals[positions] = np.maximum(vals[positions], 50.0) * (mag * 6.0)
                        batch[col] = vals
                if "dur" in batch.columns:
                    dur_vals = batch["dur"].to_numpy(dtype=np.float64, copy=True)
                    dur_vals[positions] = np.clip(dur_vals[positions] * 0.1, 1e-4, None)
                    batch["dur"] = dur_vals
                if "ct_state_ttl" in batch.columns:
                    ttl_vals = batch["ct_state_ttl"].to_numpy(dtype=np.int64, copy=True)
                    ttl_vals[positions] = 6
                    batch["ct_state_ttl"] = ttl_vals
                if "label" in batch.columns:
                    lbl_vals = batch["label"].to_numpy(dtype=np.int64, copy=True)
                    lbl_vals[positions] = 1
                    batch["label"] = lbl_vals
                if "attack_cat" in batch.columns:
                    cat_vals = batch["attack_cat"].astype(object).to_numpy(copy=True)
                    cat_vals[positions] = "NovelDrift"
                    batch["attack_cat"] = cat_vals

        self.remaining_ticks -= 1
        if self.remaining_ticks <= 0:
            self.mode = None

        return batch, True
