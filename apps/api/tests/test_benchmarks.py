"""Tests for offline benchmark baselines, metrics, and end-to-end harness."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from benchmarks.baselines import IsolationForestBaseline, StaticDBSCANBaseline  # noqa: E402
from benchmarks.metrics import (  # noqa: E402
    compute_drift_detection_delay,
    compute_post_drift_fpr,
    compute_pr_auc,
    compute_precision_recall_f1,
)
from benchmarks.run_benchmarks import run_benchmark_suite  # noqa: E402


def _make_df(rows: int = 800, seed: int = 11) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    labels = (rng.random(rows) < 0.15).astype(np.int64)
    return pd.DataFrame(
        {
            "stime": 1_421_927_000.0 + np.arange(rows, dtype=np.float64),
            "proto": rng.choice(["tcp", "udp", "icmp"], size=rows),
            "service": rng.choice(["-", "http", "dns"], size=rows),
            "state": rng.choice(["FIN", "CON", "INT"], size=rows),
            "dur": rng.uniform(0.01, 2.0, size=rows),
            "sbytes": np.where(
                labels == 1,
                rng.integers(20000, 90000, size=rows),
                rng.integers(100, 1500, size=rows),
            ),
            "dbytes": rng.integers(50, 2000, size=rows),
            "rate": rng.uniform(5.0, 200.0, size=rows),
            "sttl": rng.choice([31, 62, 254], size=rows),
            "dttl": rng.choice([29, 60, 252], size=rows),
            "sload": rng.uniform(200.0, 15000.0, size=rows),
            "dload": rng.uniform(100.0, 10000.0, size=rows),
            "spkts": rng.integers(1, 50, size=rows),
            "dpkts": rng.integers(0, 40, size=rows),
            "ct_state_ttl": rng.integers(0, 4, size=rows),
            "ct_srv_src": rng.integers(1, 10, size=rows),
            "ct_srv_dst": rng.integers(1, 10, size=rows),
            "attack_cat": np.where(labels == 1, "Exploits", "Normal"),
            "label": labels,
        }
    )


def test_baselines_anti_leakage_strictly_warmup_fit() -> None:
    df = _make_df(600)
    warmup_clean = df.iloc[:300].copy()
    batch = df.iloc[300:360].copy()

    # Flipping labels or injecting future outliers must not alter warmup-fitted baseline scores.
    batch_flipped = batch.copy()
    batch_flipped["label"] = 1 - batch_flipped["label"]
    batch_flipped["attack_cat"] = "Flipped"

    if_base = IsolationForestBaseline(random_state=42).fit_warmup(warmup_clean)
    s1 = if_base.score_batch(batch)
    s2 = if_base.score_batch(batch_flipped)
    assert np.array_equal(s1, s2)
    assert np.all((s1 >= 0.0) & (s1 <= 1.0))

    db_base = StaticDBSCANBaseline(random_state=42).fit_warmup(warmup_clean)
    d1 = db_base.score_batch(batch)
    d2 = db_base.score_batch(batch_flipped)
    assert np.array_equal(d1, d2)
    assert np.all((d1 >= 0.0) & (d1 <= 1.0))
    assert db_base.n_core_points_ > 0


def test_metrics_helpers_and_edge_cases() -> None:
    # Degenerate empty / all-zero cases.
    assert compute_pr_auc(np.array([], dtype=np.int64), np.array([])) == 0.0
    assert compute_pr_auc(np.zeros(5, dtype=np.int64), np.linspace(0, 1, 5)) == 0.0
    assert compute_precision_recall_f1(np.array([]), np.array([])) == {
        "precision": 0.0,
        "recall": 0.0,
        "f1": 0.0,
    }

    # Standard scoring & post-drift FPR window.
    y_true = np.array([0, 0, 1, 1, 0, 0])
    y_score = np.array([0.1, 0.7, 0.9, 0.8, 0.8, 0.2])
    ticks = np.array([1, 1, 2, 2, 10, 10])
    assert compute_pr_auc(y_true, y_score) > 0.7
    assert np.isclose(
        compute_post_drift_fpr(y_true, y_score, ticks, drift_tick=10, window_ticks=5),
        0.5,
    )

    # Drift detection delay.
    assert compute_drift_detection_delay([5, 12, 20], 10) == 2
    assert compute_drift_detection_delay([5, 9], 10) is None
    assert compute_drift_detection_delay([], 10) is None


def test_run_benchmark_suite_end_to_end_schema(tmp_path: Path) -> None:
    df = _make_df(750)
    data_path = tmp_path / "mini_stream.parquet"
    out_path = tmp_path / "latest.json"
    db_path = tmp_path / "bench.db"
    df.to_parquet(data_path, index=False)

    report = run_benchmark_suite(
        data_path=data_path,
        output_path=out_path,
        warmup_rows=250,
        batch_size=50,
        drift_tick=4,
        max_stream_rows=500,
        persist_db=True,
        db_path=db_path,
        seed=42,
    )

    assert out_path.is_file()
    raw_text = out_path.read_text(encoding="utf-8")
    assert "/home/" not in raw_text
    loaded = json.loads(raw_text)
    for key in (
        "dataset_profile",
        "model_comparison",
        "drift_comparison",
        "budget_ablation",
        "matched_ablation",
        "adaptation_ablation",
        "no_injection_control",
        "twin_warmup_r2",
        "fpr_trajectory",
    ):
        assert key in loaded
        assert key in report

    assert len(loaded["model_comparison"]) == 4
    assert len(loaded["drift_comparison"]) == 4
    assert len(loaded["budget_ablation"]) == 6
    assert len(loaded["matched_ablation"]) == 5
    assert len(loaded["adaptation_ablation"]) == 2
    assert len(loaded["no_injection_control"]) == 2
    assert "mean_r2" in loaded["twin_warmup_r2"]
    assert len(loaded["fpr_trajectory"]) >= 2


def test_routes_benchmarks_writes_to_runtime_file_not_latest_json() -> None:
    from src.api.routes_benchmarks import DEFAULT_LATEST_JSON, RUNTIME_BENCHMARK_JSON

    assert RUNTIME_BENCHMARK_JSON != DEFAULT_LATEST_JSON
    assert RUNTIME_BENCHMARK_JSON.name == "runtime_benchmark.json"
    assert RUNTIME_BENCHMARK_JSON.parent.name == "data"
