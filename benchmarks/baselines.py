"""Static, warmup-only anomaly detection baselines for fair offline benchmarking."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd
from sklearn.cluster import DBSCAN
from sklearn.decomposition import PCA
from sklearn.ensemble import IsolationForest
from sklearn.neighbors import NearestNeighbors
from sklearn.preprocessing import StandardScaler
from src.engine.preprocessor import ChronologicalPreprocessor


class IsolationForestBaseline:
    """Static IsolationForest fit strictly on chronological warmup rows."""

    def __init__(
        self,
        *,
        n_estimators: int = 100,
        contamination: str | float = "auto",
        exclude_features: Sequence[str] | None = None,
        include_only_features: Sequence[str] | None = None,
        random_state: int = 42,
    ) -> None:
        self.n_estimators = int(n_estimators)
        self.contamination = contamination
        self.exclude_features = list(exclude_features) if exclude_features else None
        self.include_only_features = (
            list(include_only_features) if include_only_features is not None else None
        )
        self.random_state = int(random_state)

        self._preprocessor = ChronologicalPreprocessor(
            exclude_features=self.exclude_features,
            include_only_features=self.include_only_features,
        )
        self._model: IsolationForest | None = None
        self._raw_low: float = 0.0
        self._raw_high: float = 1.0
        self._fitted = False

    def featurize_batch(self, df: pd.DataFrame) -> np.ndarray:
        """Transform a chronological batch using warmup-fitted preprocessor only."""
        batch = self._preprocessor.transform_batch(df)
        parts = [p for p in (batch.context, batch.telemetry) if p.shape[1] > 0]
        if not parts:
            raise ValueError("Feature selection produced zero columns for IsolationForestBaseline.")
        return np.hstack(parts).astype(np.float64, copy=False)

    def fit_warmup(self, df_warmup: pd.DataFrame) -> IsolationForestBaseline:
        """Fit preprocessor, IsolationForest, and score scaler strictly on warmup."""
        self._preprocessor = ChronologicalPreprocessor(
            exclude_features=self.exclude_features,
            include_only_features=self.include_only_features,
        ).fit_warmup(df_warmup)
        x_warm = self.featurize_batch(df_warmup)

        self._model = IsolationForest(
            n_estimators=self.n_estimators,
            contamination=self.contamination,
            random_state=self.random_state,
            n_jobs=1,
        )
        self._model.fit(x_warm)

        # Normalize -decision_function(X) to [0, 1] using warmup-only quantiles.
        raw_scores = -self._model.decision_function(x_warm)
        self._raw_low = float(np.percentile(raw_scores, 5.0))
        self._raw_high = float(np.percentile(raw_scores, 99.0))
        if self._raw_high - self._raw_low < 1e-6:
            self._raw_high = self._raw_low + 1.0
        self._fitted = True
        return self

    def score_matrix(self, x_batch: np.ndarray) -> np.ndarray:
        """Score an already-featurized batch without updating any model state."""
        if not self._fitted or self._model is None:
            raise RuntimeError("IsolationForestBaseline must be fit with fit_warmup() first.")
        raw_scores = -self._model.decision_function(x_batch)
        norm = (raw_scores - self._raw_low) / (self._raw_high - self._raw_low)
        return np.clip(norm, 0.0, 1.0).astype(np.float64)

    def score_batch(self, df_batch: pd.DataFrame) -> np.ndarray:
        """Score an incoming chronological batch without updating any model state."""
        return self.score_matrix(self.featurize_batch(df_batch))


class StaticDBSCANBaseline:
    """Static PCA + DBSCAN core-distance baseline fit strictly on warmup rows."""

    def __init__(
        self,
        *,
        max_pca_components: int = 8,
        min_samples: int = 5,
        calibration_window_size: int = 500,
        random_state: int = 42,
    ) -> None:
        self.max_pca_components = int(max_pca_components)
        self.min_samples = int(min_samples)
        self.calibration_window_size = int(calibration_window_size)
        self.random_state = int(random_state)

        self._preprocessor = ChronologicalPreprocessor()
        self._scaler = StandardScaler()
        self._pca: PCA | None = None
        self._nn: NearestNeighbors | None = None
        self.eps_: float = 1.0
        self.n_core_points_: int = 0
        self._fitted = False

    def _featurize(self, df: pd.DataFrame) -> np.ndarray:
        batch = self._preprocessor.transform_batch(df)
        return np.hstack([batch.context, batch.telemetry]).astype(np.float64, copy=False)

    def _calibrate_eps(self, pca_warmup: np.ndarray) -> float:
        n_samples = pca_warmup.shape[0]
        if n_samples <= self.min_samples:
            return 1.5
        cal_size = min(n_samples, self.calibration_window_size)
        if n_samples > cal_size:
            rng = np.random.default_rng(self.random_state)
            idx = rng.choice(n_samples, size=cal_size, replace=False)
            sample = pca_warmup[idx]
        else:
            sample = pca_warmup

        k = min(self.min_samples + 1, sample.shape[0])
        nn = NearestNeighbors(n_neighbors=k, metric="euclidean")
        nn.fit(sample)
        distances, _ = nn.kneighbors(sample)
        raw_eps = float(np.percentile(distances[:, -1], 90.0))
        return float(np.clip(raw_eps, 0.25, 10.0))

    def fit_warmup(self, df_warmup: pd.DataFrame) -> StaticDBSCANBaseline:
        """Fit preprocessor, PCA, DBSCAN eps calibration, and static core index on warmup."""
        self._preprocessor = ChronologicalPreprocessor().fit_warmup(df_warmup)
        x_warm = self._featurize(df_warmup)
        scaled = self._scaler.fit_transform(x_warm)

        n_comp = min(self.max_pca_components, scaled.shape[1], scaled.shape[0])
        self._pca = PCA(n_components=n_comp, random_state=self.random_state)
        pca_warm = np.asarray(self._pca.fit_transform(scaled), dtype=np.float64)

        self.eps_ = self._calibrate_eps(pca_warm)

        # Subsample warmup if very large so DBSCAN core extraction stays fast on CPU.
        if pca_warm.shape[0] > 4000:
            rng = np.random.default_rng(self.random_state)
            idx = rng.choice(pca_warm.shape[0], size=4000, replace=False)
            db_input = pca_warm[idx]
        else:
            db_input = pca_warm

        db = DBSCAN(eps=self.eps_, min_samples=self.min_samples)
        db.fit(db_input)
        core_indices = db.core_sample_indices_
        core_points = db_input[core_indices] if len(core_indices) > 0 else db_input
        self.n_core_points_ = int(core_points.shape[0])

        self._nn = NearestNeighbors(n_neighbors=1, metric="euclidean")
        self._nn.fit(core_points)
        self._fitted = True
        return self

    def score_batch(self, df_batch: pd.DataFrame) -> np.ndarray:
        """Score incoming points by static nearest-core distance normalized by eps."""
        if not self._fitted or self._pca is None or self._nn is None:
            raise RuntimeError("StaticDBSCANBaseline must be fit with fit_warmup() first.")
        x_batch = self._featurize(df_batch)
        scaled = self._scaler.transform(x_batch)
        pca_batch = np.asarray(self._pca.transform(scaled), dtype=np.float64)

        distances, _ = self._nn.kneighbors(pca_batch)
        # distance == eps maps to 0.5; distance > eps (> 0.5) behaves as an outlier.
        ratios = distances[:, 0] / max(self.eps_, 1e-6)
        return np.clip(ratios * 0.5, 0.0, 1.0).astype(np.float64)
