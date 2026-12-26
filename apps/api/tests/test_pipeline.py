"""End-to-end tests, anti-leakage verification, and latency/memory benchmark for pipeline."""

from __future__ import annotations

import resource
from pathlib import Path

import numpy as np
import pandas as pd
from src.engine.pipeline import TwinHybridEngine

REPO_ROOT = Path(__file__).resolve().parents[3]
SYNTHETIC_PARQUET = REPO_ROOT / "data" / "processed" / "unsw_stream.parquet"


def _load_stream_df() -> pd.DataFrame:
    return pd.read_parquet(SYNTHETIC_PARQUET)


def test_pipeline_anti_leakage_label_flip_invariance() -> None:
    df_clean = _load_stream_df().iloc[:4800].copy()
    df_flipped = df_clean.copy()
    # Flip EVERY post-warmup ground-truth label; unsupervised scores MUST be identical.
    df_flipped.loc[4000:, "label"] = 1 - df_flipped.loc[4000:, "label"]
    df_flipped.loc[4000:, "attack_cat"] = "Flipped"

    eng_clean = TwinHybridEngine(
        dataframe=df_clean,
        warmup_rows=4000,
        batch_size=50,
        random_seed=42,
    )
    eng_flipped = TwinHybridEngine(
        dataframe=df_flipped,
        warmup_rows=4000,
        batch_size=50,
        random_seed=42,
    )
    eng_clean.initialize_warmup()
    eng_flipped.initialize_warmup()

    for _ in range(10):
        res_clean = eng_clean.step_batch()
        res_flipped = eng_flipped.step_batch()
        assert np.array_equal(res_clean.unsupervised_scores, res_flipped.unsupervised_scores)
        assert np.array_equal(res_clean.residual_norms, res_flipped.residual_norms)
        assert np.array_equal(res_clean.dbscan_outliers, res_flipped.dbscan_outliers)


def test_pipeline_drift_injection_triggers_detection_and_adaptation() -> None:
    df = _load_stream_df().iloc[:6500].copy()
    engine = TwinHybridEngine(
        dataframe=df,
        warmup_rows=4000,
        batch_size=50,
        detector="adwin",
        cooldown_ticks=5,
        random_seed=42,
    )
    engine.initialize_warmup()

    # Let detector stabilize for 15 ticks.
    for _ in range(15):
        res = engine.step_batch()
        assert res.drift_injected is False

    # Inject a strong covariate shift and confirm ADWIN triggers + adapts.
    engine.inject_drift("covariate", magnitude=3.5, duration_ticks=25)
    drift_detected_any = False
    adapted_any = False
    for _ in range(30):
        res = engine.step_batch()
        if res.drift_update.drift_detected:
            drift_detected_any = True
        if res.adaptation_applied:
            adapted_any = True

    assert drift_detected_any is True
    assert adapted_any is True
    snap = engine.get_snapshot()
    assert snap["twin_adaptations"] >= 1
    assert snap["topology_adaptations"] >= 1


def test_pipeline_performance_and_memory_smoke_100_ticks() -> None:
    df = _load_stream_df()
    assert len(df) >= 9000, "Expected synthetic 10,000-row stream."

    engine = TwinHybridEngine(
        dataframe=df,
        warmup_rows=4000,
        batch_size=50,
        dbscan_window_size=500,
        random_seed=42,
    )
    engine.initialize_warmup()

    latencies_ms: list[float] = []
    num_ticks = 110
    for _ in range(num_ticks):
        res = engine.step_batch()
        latencies_ms.append(res.metrics.latency_ms)

    median_ms = float(np.median(latencies_ms))
    p95_ms = float(np.percentile(latencies_ms, 95.0))
    peak_rss_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0

    print(
        f"\n[Perf Smoke] ticks={num_ticks} | median_latency={median_ms:.2f} ms | "
        f"p95_latency={p95_ms:.2f} ms | peak_rss={peak_rss_mb:.1f} MB"
    )

    assert median_ms < 80.0
    assert p95_ms < 120.0
    assert engine.get_snapshot()["dbscan_window_length"] <= 500
