"""Chronological preprocessing with strict warmup-only fitting (zero future leakage)."""

from __future__ import annotations

from collections.abc import Sequence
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


def _filter_columns(
    cols: tuple[str, ...],
    exclude: set[str],
    include_only: set[str] | None,
) -> tuple[str, ...]:
    if include_only is not None:
        return tuple(c for c in cols if c in include_only and c not in exclude)
    return tuple(c for c in cols if c not in exclude)


@dataclass(frozen=True)
class TransformedBatch:
    """Separated feature matrices produced from a chronological batch."""

    context: np.ndarray
    telemetry: np.ndarray
    stime: np.ndarray


class ChronologicalPreprocessor:
    """Fits scalers/encoders exclusively on warmup rows to prevent temporal leakage."""

    def __init__(
        self,
        *,
        exclude_features: Sequence[str] | None = None,
        include_only_features: Sequence[str] | None = None,
    ) -> None:
        exclude = set(exclude_features) if exclude_features else set()
        include_only = set(include_only_features) if include_only_features is not None else None

        self.context_categorical_cols = _filter_columns(
            CONTEXT_CATEGORICAL_COLS, exclude, include_only
        )
        self.context_numeric_cols = _filter_columns(CONTEXT_NUMERIC_COLS, exclude, include_only)
        self.telemetry_target_cols = _filter_columns(TELEMETRY_TARGET_COLS, exclude, include_only)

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

    def _extract_context_cat(self, df: pd.DataFrame) -> pd.DataFrame | None:
        if not self.context_categorical_cols:
            return None
        return df[list(self.context_categorical_cols)].astype(str)

    def _extract_context_num(self, df: pd.DataFrame) -> np.ndarray | None:
        if not self.context_numeric_cols:
            return None
        return df[list(self.context_numeric_cols)].to_numpy(dtype=np.float64)

    def _extract_telemetry(self, df: pd.DataFrame) -> np.ndarray | None:
        if not self.telemetry_target_cols:
            return None
        raw = df[list(self.telemetry_target_cols)].to_numpy(dtype=np.float64)
        return np.log1p(np.clip(raw, 0.0, None))

    def fit_warmup(self, df_warmup: pd.DataFrame) -> ChronologicalPreprocessor:
        """Fit all encoders and scalers strictly on the initial warmup slice."""
        if df_warmup.empty:
            raise ValueError("Warmup dataframe cannot be empty.")
        assert_monotonic_stime(df_warmup)

        cat_frame = self._extract_context_cat(df_warmup)
        ctx_num = self._extract_context_num(df_warmup)
        telemetry = self._extract_telemetry(df_warmup)

        if cat_frame is not None:
            self._cat_encoder.fit(cat_frame)
        if ctx_num is not None:
            self._context_scaler.fit(ctx_num)
            self.context_mean_ = self._context_scaler.mean_.copy()
            self.context_scale_ = self._context_scaler.scale_.copy()
        else:
            self.context_mean_ = np.empty(0, dtype=np.float64)
            self.context_scale_ = np.empty(0, dtype=np.float64)

        if telemetry is not None:
            self._telemetry_scaler.fit(telemetry)
            self.mean_ = self._telemetry_scaler.mean_.copy()
            self.scale_ = self._telemetry_scaler.scale_.copy()
        else:
            self.mean_ = np.empty(0, dtype=np.float64)
            self.scale_ = np.empty(0, dtype=np.float64)

        self._fitted = True
        return self

    def transform_batch(self, df_batch: pd.DataFrame) -> TransformedBatch:
        """Transform a chronological batch using warmup-fitted statistics only."""
        if not self._fitted:
            raise RuntimeError("ChronologicalPreprocessor must be fit with fit_warmup() first.")
        assert_monotonic_stime(df_batch)

        n_rows = len(df_batch)
        ctx_parts: list[np.ndarray] = []
        ctx_num = self._extract_context_num(df_batch)
        if ctx_num is not None:
            ctx_parts.append(self._context_scaler.transform(ctx_num))
        cat_frame = self._extract_context_cat(df_batch)
        if cat_frame is not None:
            ctx_parts.append(self._cat_encoder.transform(cat_frame))

        if ctx_parts:
            context = np.hstack(ctx_parts).astype(np.float64, copy=False)
        else:
            context = np.empty((n_rows, 0), dtype=np.float64)

        tel_raw = self._extract_telemetry(df_batch)
        if tel_raw is not None:
            telemetry = self._telemetry_scaler.transform(tel_raw).astype(np.float64, copy=False)
        else:
            telemetry = np.empty((n_rows, 0), dtype=np.float64)

        stime = df_batch["stime"].to_numpy(dtype=np.float64, copy=True)
        return TransformedBatch(context=context, telemetry=telemetry, stime=stime)
