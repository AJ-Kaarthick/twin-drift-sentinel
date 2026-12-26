"""Chronological preprocessing with strict warmup-only fitting (zero future leakage)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.preprocessing import OneHotEncoder, StandardScaler

CONTEXT_CATEGORICAL_COLS = ("proto", "service", "state")
CONTEXT_NUMERIC_COLS = ("sttl", "dttl", "ct_state_ttl", "ct_srv_src", "ct_srv_dst")
TELEMETRY_TARGET_COLS = ("dur", "sbytes", "dbytes", "rate", "sload", "dload", "spkts", "dpkts")


def assert_monotonic_stime(df: pd.DataFrame) -> None:
    """Raise ValueError if `stime` is missing or not monotonically non-decreasing."""
    if "stime" not in df.columns:
        raise ValueError("Dataset is missing required 'stime' column.")
    stime = df["stime"].to_numpy()
    if np.isnan(stime).any():
        raise ValueError("Column 'stime' contains NaN values.")
    if len(stime) > 1 and not np.all(stime[1:] >= stime[:-1]):
        raise ValueError("Dataset timestamps ('stime') are not monotonically non-decreasing.")


@dataclass(frozen=True)
class TransformedBatch:
    """Separated feature matrices produced from a chronological batch."""

    context: np.ndarray
    telemetry: np.ndarray
    stime: np.ndarray


class ChronologicalPreprocessor:
    """Fits scalers/encoders exclusively on warmup rows to prevent temporal leakage."""

    def __init__(self) -> None:
        self._cat_encoder = OneHotEncoder(handle_unknown="ignore", sparse_output=False)
        self._context_scaler = StandardScaler()
        self._telemetry_scaler = StandardScaler()
        self._fitted = False

        # Warmup-only statistics exposed for inspection and anti-leakage tests.
        self.mean_: np.ndarray | None = None
        self.scale_: np.ndarray | None = None
        self.context_mean_: np.ndarray | None = None
        self.context_scale_: np.ndarray | None = None

    @staticmethod
    def load_parquet(path: Path | str) -> pd.DataFrame:
        """Load parquet dataset and assert chronological ordering."""
        df = pd.read_parquet(Path(path))
        assert_monotonic_stime(df)
        return df

    @staticmethod
    def _extract_context_cat(df: pd.DataFrame) -> pd.DataFrame:
        return df[list(CONTEXT_CATEGORICAL_COLS)].astype(str)

    @staticmethod
    def _extract_context_num(df: pd.DataFrame) -> np.ndarray:
        return df[list(CONTEXT_NUMERIC_COLS)].to_numpy(dtype=np.float64)

    @staticmethod
    def _extract_telemetry(df: pd.DataFrame) -> np.ndarray:
        raw = df[list(TELEMETRY_TARGET_COLS)].to_numpy(dtype=np.float64)
        return np.log1p(np.clip(raw, 0.0, None))

    def fit_warmup(self, df_warmup: pd.DataFrame) -> ChronologicalPreprocessor:
        """Fit all encoders and scalers strictly on the initial warmup slice."""
        if df_warmup.empty:
            raise ValueError("Warmup dataframe cannot be empty.")
        assert_monotonic_stime(df_warmup)

        cat_frame = self._extract_context_cat(df_warmup)
        ctx_num = self._extract_context_num(df_warmup)
        telemetry = self._extract_telemetry(df_warmup)

        self._cat_encoder.fit(cat_frame)
        self._context_scaler.fit(ctx_num)
        self._telemetry_scaler.fit(telemetry)

        self.context_mean_ = self._context_scaler.mean_.copy()
        self.context_scale_ = self._context_scaler.scale_.copy()
        self.mean_ = self._telemetry_scaler.mean_.copy()
        self.scale_ = self._telemetry_scaler.scale_.copy()
        self._fitted = True
        return self

    def transform_batch(self, df_batch: pd.DataFrame) -> TransformedBatch:
        """Transform a chronological batch using warmup-fitted statistics only."""
        if not self._fitted:
            raise RuntimeError("ChronologicalPreprocessor must be fit with fit_warmup() first.")
        assert_monotonic_stime(df_batch)

        cat_encoded = self._cat_encoder.transform(self._extract_context_cat(df_batch))
        ctx_scaled = self._context_scaler.transform(self._extract_context_num(df_batch))
        context = np.hstack([ctx_scaled, cat_encoded]).astype(np.float64, copy=False)
        telemetry = self._telemetry_scaler.transform(self._extract_telemetry(df_batch)).astype(
            np.float64, copy=False
        )
        stime = df_batch["stime"].to_numpy(dtype=np.float64, copy=True)
        return TransformedBatch(context=context, telemetry=telemetry, stime=stime)
