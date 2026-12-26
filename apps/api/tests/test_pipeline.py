"""End-to-end tests, anti-leakage verification, audit regression checks, and perf smoke."""

from __future__ import annotations

import resource
from pathlib import Path

import numpy as np
import pandas as pd
from src.engine.pipeline import TwinHybridEngine


def test_pipeline_anti_leakage_label_flip_invariance(synthetic_parquet_path: Path) -> None:
    df_clean = pd.read_parquet(synthetic_parquet_path).iloc[:4800].copy()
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
    info_clean = eng_clean.initialize_warmup()
    eng_flipped.initialize_warmup()

    # Correlated synthetic stream must give meaningful Behavioral Twin baseline R^2 > 0.5.
    assert info_clean["warmup_mean_r2"] > 0.5
    assert eng_clean.warmup_mean_r2 > 0.5
    assert len(eng_clean.warmup_r2_per_target) == 8

    for _ in range(10):
        res_clean = eng_clean.step_batch()
        res_flipped = eng_flipped.step_batch()
        assert np.array_equal(res_clean.unsupervised_scores, res_flipped.unsupervised_scores)
        assert np.array_equal(res_clean.residual_norms, res_flipped.residual_norms)
        assert np.array_equal(res_clean.dbscan_outliers, res_flipped.dbscan_outliers)
        assert res_clean.residual_shift_ratio > 0.0
        # Top-ranked alerts must always carry non-empty deviation explanations.
        top_idx = int(np.argmax(np.maximum(res_clean.hybrid_scores, res_clean.unsupervised_scores)))
        assert len(res_clean.top_deviations[top_idx]) == 3


def test_pipeline_drift_injection_triggers_detection_and_adaptation(
    synthetic_parquet_path: Path,
) -> None:
    df = pd.read_parquet(synthetic_parquet_path).iloc[:6500].copy()
    engine = TwinHybridEngine(
        dataframe=df,
        warmup_rows=4000,
        batch_size=50,
        detector="adwin",
        cooldown_ticks=5,
        random_seed=42,
    )
    engine.initialize_warmup()

    for _ in range(15):
        res = engine.step_batch()
        assert res.drift_injected is False

    engine.inject_drift("covariate", magnitude=3.5, duration_ticks=25)
    drift_detected_any = False
    adapted_any = False
    max_shift_ratio = 0.0
    for _ in range(30):
        res = engine.step_batch()
        max_shift_ratio = max(max_shift_ratio, res.residual_shift_ratio)
        if res.drift_update.drift_detected:
            drift_detected_any = True
        if res.adaptation_applied:
            adapted_any = True

    assert drift_detected_any is True
    assert adapted_any is True
    assert max_shift_ratio > 2.0
    snap = engine.get_snapshot()
    assert snap["twin_adaptations"] >= 1
    assert snap["topology_adaptations"] >= 1


def test_pipeline_skips_adaptation_on_pure_attack_burst(synthetic_parquet_path: Path) -> None:
    df = pd.read_parquet(synthetic_parquet_path).iloc[:6000].copy()
    engine = TwinHybridEngine(
        dataframe=df,
        warmup_rows=4000,
        batch_size=50,
        detector="adwin",
        cooldown_ticks=5,
        min_normal_adapt_count=15,
        random_seed=42,
    )
    engine.initialize_warmup()

    # Let ADWIN establish a stable pre-drift baseline first.
    for _ in range(15):
        engine.step_batch()

    # Keep normal buffer empty to simulate a pure attack burst with zero low-score flows.
    engine.inject_drift("covariate", magnitude=4.0, duration_ticks=30)
    skipped_reason: str | None = None
    for _ in range(35):
        engine._normal_ctx_buf.clear()
        engine._normal_tgt_buf.clear()
        engine._normal_feat_buf.clear()
        res = engine.step_batch()
        if res.drift_update.drift_detected:
            assert res.adaptation_applied is False
            skipped_reason = res.adaptation_skipped_reason
            break

    assert skipped_reason == "insufficient_low_score_flows"


def test_pipeline_performance_and_memory_smoke_100_ticks(synthetic_parquet_path: Path) -> None:
    df = pd.read_parquet(synthetic_parquet_path)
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
