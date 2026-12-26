"""Behavioral Twin: multi-output Ridge regression baseline with smooth adaptation."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from sklearn.linear_model import Ridge
from sklearn.metrics import r2_score

from src.engine.preprocessor import TELEMETRY_TARGET_COLS


@dataclass(frozen=True)
class FeatureDeviation:
    """Signed residual deviation for a single telemetry target feature."""

    feature: str
    residual: float


@dataclass(frozen=True)
class TwinPrediction:
    """Predicted telemetry, residuals, norms, and optional top feature deviations."""

    predicted: np.ndarray
    residuals: np.ndarray
    residual_norms: np.ndarray
    top_deviations: dict[int, list[FeatureDeviation]]


class BehavioralTwin:
    """Predicts expected telemetry from context features strictly fit on warmup."""

    def __init__(
        self,
        *,
        alpha: float = 1.0,
        feature_names: Sequence[str] = TELEMETRY_TARGET_COLS,
    ) -> None:
        self.alpha = float(alpha)
        self.feature_names = tuple(feature_names)
        self.coef_: np.ndarray | None = None
        self.intercept_: np.ndarray | None = None
        self._fitted = False
        self.adaptation_count = 0
        self.warmup_r2_per_target: dict[str, float] = {}
        self.warmup_mean_r2: float = 0.0

    @property
    def is_fitted(self) -> bool:
        return self._fitted

    def fit_warmup(self, context_x: np.ndarray, target_y: np.ndarray) -> BehavioralTwin:
        """Fit the baseline Ridge model strictly on chronological warmup data."""
        if context_x.ndim != 2 or target_y.ndim != 2:
            raise ValueError("context_x and target_y must be 2D arrays.")
        if context_x.shape[0] == 0 or context_x.shape[0] != target_y.shape[0]:
            raise ValueError("context_x and target_y must be non-empty with matching row counts.")
        if target_y.shape[1] != len(self.feature_names):
            raise ValueError(
                f"Expected {len(self.feature_names)} target features, got {target_y.shape[1]}."
            )

        # Compute chronological 80/20 out-of-sample R^2 strictly inside warmup window.
        n_rows = context_x.shape[0]
        r2_map: dict[str, float] = {}
        if n_rows >= 10:
            split = max(5, int(n_rows * 0.8))
            val_model = Ridge(alpha=self.alpha)
            val_model.fit(context_x[:split], target_y[:split])
            val_pred = np.asarray(val_model.predict(context_x[split:]), dtype=np.float64)
            if val_pred.ndim == 1:
                val_pred = val_pred.reshape(-1, 1)
            for j, name in enumerate(self.feature_names):
                y_val = target_y[split:, j]
                if float(np.var(y_val)) < 1e-12:
                    r2_map[name] = 0.0
                else:
                    r2_map[name] = float(r2_score(y_val, val_pred[:, j]))
        else:
            for name in self.feature_names:
                r2_map[name] = 0.0
        self.warmup_r2_per_target = r2_map
        self.warmup_mean_r2 = float(np.mean(list(r2_map.values()))) if r2_map else 0.0

        model = Ridge(alpha=self.alpha)
        model.fit(context_x, target_y)

        coef = np.asarray(model.coef_, dtype=np.float64)
        if coef.ndim == 1:
            coef = coef.reshape(1, -1)
        intercept = np.atleast_1d(np.asarray(model.intercept_, dtype=np.float64))

        self.coef_ = coef.copy()
        self.intercept_ = intercept.copy()
        self._fitted = True
        self.adaptation_count = 0
        return self

    def compute_top_deviations(
        self,
        residuals: np.ndarray,
        row_indices: Sequence[int],
        top_k: int = 3,
    ) -> dict[int, list[FeatureDeviation]]:
        """Return the top-k largest absolute signed residuals per requested row index."""
        k = max(1, min(top_k, len(self.feature_names)))
        deviations: dict[int, list[FeatureDeviation]] = {}
        n_rows = residuals.shape[0]
        for idx in row_indices:
            row_idx = int(idx)
            if row_idx < 0 or row_idx >= n_rows:
                continue
            row = residuals[row_idx]
            order = np.argsort(np.abs(row))[::-1][:k]
            deviations[row_idx] = [
                FeatureDeviation(feature=self.feature_names[int(j)], residual=float(row[int(j)]))
                for j in order
            ]
        return deviations

    def predict_and_residuals(
        self,
        context_x: np.ndarray,
        target_y: np.ndarray,
        *,
        top_k_indices: Sequence[int] | None = None,
        top_k: int = 3,
    ) -> TwinPrediction:
        """Predict expected telemetry and compute residuals relative to actual telemetry."""
        if not self._fitted or self.coef_ is None or self.intercept_ is None:
            raise RuntimeError("BehavioralTwin must be fit with fit_warmup() first.")

        predicted = np.asarray(context_x @ self.coef_.T + self.intercept_, dtype=np.float64)
        residuals = np.asarray(target_y - predicted, dtype=np.float64)
        residual_norms = np.linalg.norm(residuals, axis=1).astype(np.float64)

        top_deviations: dict[int, list[FeatureDeviation]] = {}
        if top_k_indices:
            top_deviations = self.compute_top_deviations(residuals, top_k_indices, top_k=top_k)

        return TwinPrediction(
            predicted=predicted,
            residuals=residuals,
            residual_norms=residual_norms,
            top_deviations=top_deviations,
        )

    def adapt(
        self,
        context_normal: np.ndarray,
        target_normal: np.ndarray,
        *,
        blend_alpha: float = 0.35,
    ) -> bool:
        """Smoothly blend coefficients toward a Ridge fit on recent verified-normal flows."""
        if not self._fitted or self.coef_ is None or self.intercept_ is None:
            raise RuntimeError("BehavioralTwin must be fit with fit_warmup() first.")
        if not (0.0 < blend_alpha <= 1.0):
            raise ValueError("blend_alpha must be in the interval (0, 1].")
        if context_normal.shape[0] < 5 or context_normal.shape[0] != target_normal.shape[0]:
            return False

        temp_model = Ridge(alpha=self.alpha)
        temp_model.fit(context_normal, target_normal)

        new_coef = np.asarray(temp_model.coef_, dtype=np.float64)
        if new_coef.ndim == 1:
            new_coef = new_coef.reshape(1, -1)
        new_intercept = np.atleast_1d(np.asarray(temp_model.intercept_, dtype=np.float64))

        self.coef_ = (1.0 - blend_alpha) * self.coef_ + blend_alpha * new_coef
        self.intercept_ = (1.0 - blend_alpha) * self.intercept_ + blend_alpha * new_intercept
        self.adaptation_count += 1
        return True
