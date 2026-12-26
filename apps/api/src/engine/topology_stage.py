"""Topology anomaly stage: warmup-fit PCA, MiniSom U-Matrix, and bounded DBSCAN."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import numpy as np
from minisom import MiniSom
from sklearn.cluster import DBSCAN
from sklearn.decomposition import PCA
from sklearn.neighbors import NearestNeighbors
from sklearn.preprocessing import StandardScaler


def _sigmoid(x: np.ndarray) -> np.ndarray:
    clipped = np.clip(x, -20.0, 20.0)
    return 1.0 / (1.0 + np.exp(-clipped))


def _robust_stats(values: np.ndarray) -> tuple[float, float]:
    """Return (median, robust_scale) with a positive floor."""
    median = float(np.median(values))
    q75, q25 = np.percentile(values, [75.0, 25.0])
    iqr = float(q75 - q25)
    std = float(np.std(values))
    scale = max(iqr / 1.349 if iqr > 1e-9 else std, 1e-3)
    return median, scale


@dataclass(frozen=True)
class TopologyScoreResult:
    """Outputs of scoring a batch through PCA, MiniSom, and sliding-window DBSCAN."""

    pca_coords: np.ndarray
    bmu_coords: list[tuple[int, int]]
    quantization_errors: np.ndarray
    u_matrix_values: np.ndarray
    dbscan_outliers: np.ndarray
    u_matrix: np.ndarray
    bmu_hit_grid: np.ndarray
    bmu_anomaly_grid: np.ndarray
    unsupervised_scores: np.ndarray


class TopologyStage:
    """Combines PCA compression, MiniSom topology, and sliding-window DBSCAN."""

    def __init__(
        self,
        *,
        grid_size: int = 12,
        max_pca_components: int = 8,
        dbscan_window_size: int = 500,
        dbscan_min_samples: int = 5,
        som_sigma: float = 1.5,
        som_learning_rate: float = 0.5,
        som_warmup_iterations: int = 600,
        random_seed: int = 42,
    ) -> None:
        self.grid_size = int(grid_size)
        self.max_pca_components = int(max_pca_components)
        self.dbscan_window_size = int(dbscan_window_size)
        self.dbscan_min_samples = int(dbscan_min_samples)
        self.som_sigma = float(som_sigma)
        self.som_learning_rate = float(som_learning_rate)
        self.som_warmup_iterations = int(som_warmup_iterations)
        self.random_seed = int(random_seed)

        self._scaler = StandardScaler()
        self._pca: PCA | None = None
        self._som: MiniSom | None = None
        self._u_matrix: np.ndarray | None = None
        self._window: deque[np.ndarray] = deque(maxlen=self.dbscan_window_size)
        self._fitted = False

        # Warmup-calibrated parameters and robust normalization statistics.
        self.n_pca_components_: int = 0
        self.eps_: float = 1.0
        self._res_stats: tuple[float, float] = (0.0, 1.0)
        self._qe_stats: tuple[float, float] = (0.0, 1.0)
        self._u_stats: tuple[float, float] = (0.0, 1.0)
        self.adaptation_count = 0

    @property
    def is_fitted(self) -> bool:
        return self._fitted

    @property
    def window_length(self) -> int:
        return len(self._window)

    def _transform_pca(self, feature_matrix: np.ndarray) -> np.ndarray:
        if self._pca is None:
            raise RuntimeError("TopologyStage must be fit with fit_warmup() first.")
        scaled = self._scaler.transform(feature_matrix)
        return np.asarray(self._pca.transform(scaled), dtype=np.float64)

    def _som_project(self, pca_coords: np.ndarray) -> tuple[list[tuple[int, int]], np.ndarray]:
        if self._som is None:
            raise RuntimeError("TopologyStage must be fit with fit_warmup() first.")
        bmu_coords: list[tuple[int, int]] = []
        weights = self._som.get_weights()
        n = pca_coords.shape[0]
        qes = np.empty(n, dtype=np.float64)
        for i in range(n):
            vec = pca_coords[i]
            u, v = self._som.winner(vec)
            bmu_coords.append((int(u), int(v)))
            qes[i] = float(np.linalg.norm(vec - weights[u, v]))
        return bmu_coords, qes

    def _calibrate_eps(self, pca_warmup: np.ndarray) -> float:
        n_samples = pca_warmup.shape[0]
        if n_samples <= self.dbscan_min_samples:
            return 1.5

        # Match calibration sample size to sliding window size so density stays aligned.
        cal_size = min(n_samples, self.dbscan_window_size)
        if n_samples > cal_size:
            rng = np.random.default_rng(self.random_seed)
            indices = rng.choice(n_samples, size=cal_size, replace=False)
            sample = pca_warmup[indices]
        else:
            sample = pca_warmup

        k = min(self.dbscan_min_samples + 1, sample.shape[0])
        nn = NearestNeighbors(n_neighbors=k, metric="euclidean")
        nn.fit(sample)
        distances, _ = nn.kneighbors(sample)
        kth_dists = distances[:, -1]
        raw_eps = float(np.percentile(kth_dists, 90.0))
        return float(np.clip(raw_eps, 0.25, 10.0))

    def fit_warmup(
        self,
        feature_matrix: np.ndarray,
        *,
        residual_norms: np.ndarray | None = None,
    ) -> TopologyStage:
        """Fit scaler, PCA, MiniSom, DBSCAN eps, and normalizer strictly on warmup vectors."""
        if feature_matrix.ndim != 2 or feature_matrix.shape[0] < 5:
            raise ValueError("feature_matrix must be 2D with at least 5 warmup rows.")

        scaled = self._scaler.fit_transform(feature_matrix)
        n_comp = min(self.max_pca_components, scaled.shape[1], scaled.shape[0])
        self._pca = PCA(n_components=n_comp, random_state=self.random_seed)
        pca_warmup = np.asarray(self._pca.fit_transform(scaled), dtype=np.float64)
        self.n_pca_components_ = int(n_comp)

        self._som = MiniSom(
            x=self.grid_size,
            y=self.grid_size,
            input_len=n_comp,
            sigma=self.som_sigma,
            learning_rate=self.som_learning_rate,
            random_seed=self.random_seed,
        )
        self._som.pca_weights_init(pca_warmup) if n_comp >= 2 else self._som.random_weights_init(
            pca_warmup
        )
        self._som.train_random(pca_warmup, num_iteration=self.som_warmup_iterations)
        self._u_matrix = np.asarray(self._som.distance_map(), dtype=np.float64)

        self.eps_ = self._calibrate_eps(pca_warmup)

        # Seed bounded sliding window with the tail of warmup embeddings.
        self._window.clear()
        tail_start = max(0, pca_warmup.shape[0] - self.dbscan_window_size)
        for i in range(tail_start, pca_warmup.shape[0]):
            self._window.append(pca_warmup[i])

        # Compute warmup-only robust statistics for calibrated anomaly scoring.
        bmus, qes = self._som_project(pca_warmup)
        u_vals = np.array([float(self._u_matrix[u, v]) for u, v in bmus], dtype=np.float64)
        if residual_norms is not None:
            res_norms = np.asarray(residual_norms, dtype=np.float64)
        else:
            res_norms = np.linalg.norm(feature_matrix, axis=1).astype(np.float64)

        self._res_stats = _robust_stats(res_norms)
        self._qe_stats = _robust_stats(qes)
        self._u_stats = _robust_stats(u_vals)
        self.adaptation_count = 0
        self._fitted = True
        return self

    def score_batch(
        self,
        feature_matrix: np.ndarray,
        *,
        residual_norms: np.ndarray | None = None,
    ) -> TopologyScoreResult:
        """Project batch into topology space and compute calibrated unsupervised scores."""
        if not self._fitted or self._som is None or self._u_matrix is None:
            raise RuntimeError("TopologyStage must be fit with fit_warmup() first.")
        if feature_matrix.ndim != 2 or feature_matrix.shape[0] == 0:
            raise ValueError("feature_matrix must be a non-empty 2D array.")

        n = feature_matrix.shape[0]
        pca_coords = self._transform_pca(feature_matrix)
        bmu_coords, qes = self._som_project(pca_coords)
        u_matrix = self._u_matrix.copy()
        u_vals = np.array([float(u_matrix[u, v]) for u, v in bmu_coords], dtype=np.float64)

        # Append current batch to bounded sliding window, then cluster ONLY that window.
        for i in range(n):
            self._window.append(pca_coords[i])

        window_arr = np.vstack(list(self._window))
        if window_arr.shape[0] >= self.dbscan_min_samples:
            labels = DBSCAN(eps=self.eps_, min_samples=self.dbscan_min_samples).fit_predict(
                window_arr
            )
            batch_labels = labels[-n:]
            dbscan_outliers = batch_labels == -1
        else:
            dbscan_outliers = np.zeros(n, dtype=bool)

        if residual_norms is not None:
            res_norms = np.asarray(residual_norms, dtype=np.float64)
        else:
            res_norms = np.linalg.norm(feature_matrix, axis=1).astype(np.float64)

        # Warmup-only robust z-scores mapped cleanly to [0.0, 1.0].
        z_res = np.clip((res_norms - self._res_stats[0]) / self._res_stats[1], -5.0, 12.0)
        z_qe = np.clip((qes - self._qe_stats[0]) / self._qe_stats[1], -5.0, 12.0)
        z_u = np.clip((u_vals - self._u_stats[0]) / self._u_stats[1], -5.0, 12.0)
        raw_signal = 0.50 * z_res + 0.30 * z_qe + 0.20 * z_u + 1.25 * dbscan_outliers.astype(
            np.float64
        )
        # Center sigmoid so median warmup traffic sits low (~0.14), clear anomalies approach 1.0.
        unsupervised_scores = np.clip(_sigmoid(raw_signal - 1.8), 0.0, 1.0).astype(np.float64)

        hit_grid = np.zeros((self.grid_size, self.grid_size), dtype=np.int64)
        score_sum_grid = np.zeros((self.grid_size, self.grid_size), dtype=np.float64)
        for i, (u, v) in enumerate(bmu_coords):
            hit_grid[u, v] += 1
            score_sum_grid[u, v] += unsupervised_scores[i]

        anomaly_grid = np.divide(
            score_sum_grid,
            hit_grid,
            out=np.zeros_like(score_sum_grid),
            where=hit_grid > 0,
        )

        return TopologyScoreResult(
            pca_coords=pca_coords,
            bmu_coords=bmu_coords,
            quantization_errors=qes,
            u_matrix_values=u_vals,
            dbscan_outliers=dbscan_outliers,
            u_matrix=u_matrix,
            bmu_hit_grid=hit_grid,
            bmu_anomaly_grid=anomaly_grid,
            unsupervised_scores=unsupervised_scores,
        )

    def adapt(
        self,
        feature_matrix_normal: np.ndarray,
        *,
        num_iterations: int = 80,
        learning_rate: float = 0.15,
    ) -> bool:
        """Run lightweight incremental MiniSom updates on recent verified-normal flows."""
        if not self._fitted or self._som is None:
            raise RuntimeError("TopologyStage must be fit with fit_warmup() first.")
        if feature_matrix_normal.ndim != 2 or feature_matrix_normal.shape[0] < 5:
            return False

        pca_normal = self._transform_pca(feature_matrix_normal)
        orig_lr = self._som._learning_rate
        orig_sigma = self._som._sigma
        try:
            self._som._learning_rate = float(learning_rate)
            self._som._sigma = max(0.8, orig_sigma * 0.6)
            self._som.train_random(pca_normal, num_iteration=int(num_iterations))
        finally:
            self._som._learning_rate = orig_lr
            self._som._sigma = orig_sigma

        self._u_matrix = np.asarray(self._som.distance_map(), dtype=np.float64)
        self.adaptation_count += 1
        return True
