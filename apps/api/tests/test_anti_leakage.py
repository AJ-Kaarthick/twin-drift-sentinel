"""Anti-leakage tests for ChronologicalPreprocessor."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from src.engine.preprocessor import TELEMETRY_TARGET_COLS, ChronologicalPreprocessor


def _build_sample_df(rows: int = 200) -> pd.DataFrame:
    rng = np.random.default_rng(7)
    stime = 1_421_927_000.0 + np.arange(rows, dtype=np.float64)
    return pd.DataFrame(
        {
            "stime": stime,
            "proto": rng.choice(["tcp", "udp", "icmp"], size=rows),
            "service": rng.choice(["-", "http", "dns"], size=rows),
            "state": rng.choice(["FIN", "CON", "INT"], size=rows),
            "dur": rng.uniform(0.01, 2.0, size=rows),
            "sbytes": rng.integers(100, 5000, size=rows),
            "dbytes": rng.integers(50, 4000, size=rows),
            "rate": rng.uniform(1.0, 200.0, size=rows),
            "sttl": rng.choice([31, 62, 254], size=rows),
            "dttl": rng.choice([29, 60, 252], size=rows),
            "sload": rng.uniform(100.0, 10000.0, size=rows),
            "dload": rng.uniform(100.0, 10000.0, size=rows),
            "spkts": rng.integers(1, 50, size=rows),
            "dpkts": rng.integers(0, 40, size=rows),
            "ct_state_ttl": rng.integers(0, 4, size=rows),
            "ct_srv_src": rng.integers(1, 10, size=rows),
            "ct_srv_dst": rng.integers(1, 10, size=rows),
            "attack_cat": np.full(rows, "Normal"),
            "label": np.zeros(rows, dtype=np.int64),
        }
    )


def test_load_parquet_rejects_out_of_order_timestamps(tmp_path: Path) -> None:
    df = _build_sample_df(50)
    # Shuffle two adjacent timestamps to violate monotonicity.
    df.loc[10, "stime"], df.loc[11, "stime"] = df.loc[11, "stime"], df.loc[10, "stime"]
    parquet_path = tmp_path / "shuffled.parquet"
    df.to_parquet(parquet_path, index=False)

    with pytest.raises(ValueError, match="monotonically non-decreasing"):
        ChronologicalPreprocessor.load_parquet(parquet_path)


def test_fit_warmup_ignores_extreme_post_warmup_outliers() -> None:
    warmup_cutoff = 100
    clean_df = _build_sample_df(200)
    poisoned_df = clean_df.copy()

    # Inject extreme outliers strictly after warmup.
    for col in TELEMETRY_TARGET_COLS:
        poisoned_df.loc[warmup_cutoff:, col] = 1e12
    poisoned_df.loc[warmup_cutoff:, "sttl"] = 999_999

    prep_clean = ChronologicalPreprocessor().fit_warmup(clean_df.iloc[:warmup_cutoff])
    prep_poisoned = ChronologicalPreprocessor().fit_warmup(poisoned_df.iloc[:warmup_cutoff])

    assert prep_clean.mean_ is not None and prep_poisoned.mean_ is not None
    assert prep_clean.scale_ is not None and prep_poisoned.scale_ is not None
    assert prep_clean.context_mean_ is not None and prep_poisoned.context_mean_ is not None
    assert prep_clean.context_scale_ is not None and prep_poisoned.context_scale_ is not None

    # Bit-for-bit equality guarantees zero future leakage.
    assert np.array_equal(prep_clean.mean_, prep_poisoned.mean_)
    assert np.array_equal(prep_clean.scale_, prep_poisoned.scale_)
    assert np.array_equal(prep_clean.context_mean_, prep_poisoned.context_mean_)
    assert np.array_equal(prep_clean.context_scale_, prep_poisoned.context_scale_)

    batch = prep_clean.transform_batch(clean_df.iloc[warmup_cutoff : warmup_cutoff + 25])
    assert batch.context.shape[0] == 25
    assert batch.telemetry.shape == (25, len(TELEMETRY_TARGET_COLS))
    assert batch.stime.shape == (25,)
