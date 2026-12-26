"""Reproducible offline benchmark and honest ablation harness for Twin-Drift Sentinel."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.config import settings  # noqa: E402
from src.engine.active_learner import ActiveLearner, SamplingStrategy, TriageLabel  # noqa: E402
from src.engine.drift_detector import DetectorName  # noqa: E402
from src.engine.drift_injector import DriftInjector, DriftMode  # noqa: E402
from src.engine.pipeline import TwinHybridEngine  # noqa: E402
from src.engine.preprocessor import ChronologicalPreprocessor  # noqa: E402
from src.runtime.store import SentinelStore  # noqa: E402

from benchmarks.baselines import IsolationForestBaseline, StaticDBSCANBaseline  # noqa: E402
from benchmarks.metrics import (  # noqa: E402
    compute_drift_detection_delay,
    compute_fpr,
    compute_post_drift_fpr,
    compute_pr_auc,
    compute_precision_recall_f1,
)

DEFAULT_DATA_PATH = REPO_ROOT / "data" / "processed" / "unsw_stream.parquet"
DEFAULT_OUTPUT_PATH = REPO_ROOT / "benchmarks" / "results" / "latest.json"
DEFAULT_WARMUP_ROWS = 4000
DEFAULT_BATCH_SIZE = 50
DEFAULT_DRIFT_TICK = 120
DEFAULT_DRIFT_MAGNITUDE = 2.5
DEFAULT_DRIFT_DURATION = 25
DEFAULT_POST_DRIFT_WINDOW = 40
DEFAULT_THRESHOLD = 0.5
DEFAULT_SEED = 42
MATCHED_SEEDS = (42, 43, 44)
TTL_FEATURES = ["sttl", "dttl", "ct_state_ttl"]


def _relative_data_path(data_path: Path) -> str:
    """Serialize a portable repo-relative data path (never leak local /home/ paths)."""
    resolved = data_path.resolve()
    try:
        return resolved.relative_to(REPO_ROOT.resolve()).as_posix()
    except ValueError:
        return resolved.name


def _build_stream_batches_with_drift(
    df: pd.DataFrame,
    *,
    warmup_rows: int,
    batch_size: int,
    drift_tick: int,
    drift_mode: DriftMode | None,
    drift_magnitude: float,
    drift_duration: int,
    seed: int = DEFAULT_SEED,
) -> tuple[np.ndarray, np.ndarray, list[pd.DataFrame]]:
    """Build identical chronological drifted batches for static baselines."""
    injector = DriftInjector(random_seed=seed)
    batches: list[pd.DataFrame] = []
    y_parts: list[np.ndarray] = []
    tick_parts: list[np.ndarray] = []

    cursor = warmup_rows
    tick = 0
    while cursor < len(df):
        tick += 1
        if drift_mode is not None and tick == drift_tick:
            injector.trigger(
                drift_mode,
                magnitude=drift_magnitude,
                duration_ticks=drift_duration,
            )
        end = min(cursor + batch_size, len(df))
        raw = df.iloc[cursor:end]
        cursor = end
        drifted, _ = injector.apply(raw)
        batches.append(drifted)
        y_parts.append(drifted["label"].to_numpy(dtype=np.int64, copy=True))
        tick_parts.append(np.full(len(drifted), tick, dtype=np.int64))

    return np.concatenate(y_parts), np.concatenate(tick_parts), batches


def _run_static_baseline(
    *,
    name: str,
    model: IsolationForestBaseline | StaticDBSCANBaseline,
    df_warmup: pd.DataFrame,
    batches: list[pd.DataFrame],
    y_true: np.ndarray,
    ticks: np.ndarray,
    drift_tick: int,
    post_drift_window: int,
    threshold: float,
) -> tuple[dict[str, Any], np.ndarray]:
    """Fit static baseline on warmup and score identical drifted batches."""
    model.fit_warmup(df_warmup)
    score_parts: list[np.ndarray] = []
    latencies_ms: list[float] = []

    for batch in batches:
        t0 = time.perf_counter()
        scores = model.score_batch(batch)
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        score_parts.append(scores)

    y_score = np.concatenate(score_parts)
    prf = compute_precision_recall_f1(y_true, y_score, threshold=threshold)
    metrics = {
        "model": name,
        "pr_auc": round(compute_pr_auc(y_true, y_score), 4),
        "overall_fpr": round(compute_fpr(y_true, y_score, threshold=threshold), 4),
        "post_drift_fpr": round(
            compute_post_drift_fpr(
                y_true,
                y_score,
                ticks,
                drift_tick=drift_tick,
                window_ticks=post_drift_window,
                threshold=threshold,
            ),
            4,
        ),
        "precision": round(prf["precision"], 4),
        "recall": round(prf["recall"], 4),
        "f1": round(prf["f1"], 4),
        "drift_detection_delay_ticks": None,
        "avg_tick_latency_ms": round(float(np.mean(latencies_ms)), 3),
        "labels_used": 0,
    }
    return metrics, y_score


def _run_iforest_active(
    *,
    name: str,
    df: pd.DataFrame,
    warmup_rows: int,
    batch_size: int,
    drift_tick: int,
    drift_mode: DriftMode,
    drift_magnitude: float,
    drift_duration: int,
    post_drift_window: int,
    threshold: float,
    budget_ratio: float = 0.01,
    exclude_features: list[str] | None = None,
    include_only_features: list[str] | None = None,
    seed: int = DEFAULT_SEED,
) -> dict[str, Any]:
    """Run IsolationForest + identical 1% ActiveLearner scoring BEFORE revealing labels."""
    df_warmup = df.iloc[:warmup_rows]
    model = IsolationForestBaseline(
        exclude_features=exclude_features,
        include_only_features=include_only_features,
        random_state=seed,
    ).fit_warmup(df_warmup)

    learner = ActiveLearner(
        budget_ratio=budget_ratio,
        sampling_strategy="uncertainty",
        unsup_escape_threshold=0.85,
        random_seed=seed,
    )
    injector = DriftInjector(random_seed=seed)

    score_parts: list[np.ndarray] = []
    y_parts: list[np.ndarray] = []
    tick_parts: list[np.ndarray] = []
    latencies_ms: list[float] = []
    labels_used = 0

    cursor = warmup_rows
    tick = 0
    y_lookup = df["label"].to_numpy(dtype=np.int64, copy=True)

    while cursor < len(df):
        tick += 1
        if tick == drift_tick:
            injector.trigger(
                drift_mode,
                magnitude=drift_magnitude,
                duration_ticks=drift_duration,
            )
        start = cursor
        end = min(cursor + batch_size, len(df))
        cursor = end
        raw_batch = df.iloc[start:end]
        drifted, _ = injector.apply(raw_batch)

        t0 = time.perf_counter()
        x_batch = model.featurize_batch(drifted)
        unsup_scores = model.score_matrix(x_batch)
        meta_features = np.hstack([x_batch, unsup_scores[:, None]])
        # Strictly score BEFORE enqueueing or revealing any label.
        hybrid_scores = learner.score_hybrid(meta_features, unsup_scores)
        flow_indices = np.arange(start, end, dtype=np.int64)
        enqueued = learner.enqueue_candidates(
            tick=tick,
            flow_indices=flow_indices,
            meta_features=meta_features,
            unsupervised_scores=unsup_scores,
            hybrid_scores=hybrid_scores,
            residual_norms=np.zeros(len(drifted), dtype=np.float64),
            dbscan_outliers=np.zeros(len(drifted), dtype=bool),
            bmu_coords=[(0, 0)] * len(drifted),
            attack_cats=[str(c) for c in drifted["attack_cat"].tolist()],
        )
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        score_parts.append(hybrid_scores)
        y_parts.append(y_lookup[start:end])
        tick_parts.append(np.full(end - start, tick, dtype=np.int64))

        for item in enqueued:
            gt_label: TriageLabel = "attack" if int(y_lookup[item.flow_index]) == 1 else "normal"
            learner.submit_label(item.id, gt_label)
            labels_used += 1

    y_true = np.concatenate(y_parts)
    y_score = np.concatenate(score_parts)
    ticks = np.concatenate(tick_parts)
    prf = compute_precision_recall_f1(y_true, y_score, threshold=threshold)
    return {
        "model": name,
        "pr_auc": round(compute_pr_auc(y_true, y_score), 4),
        "overall_fpr": round(compute_fpr(y_true, y_score, threshold=threshold), 4),
        "post_drift_fpr": round(
            compute_post_drift_fpr(
                y_true,
                y_score,
                ticks,
                drift_tick=drift_tick,
                window_ticks=post_drift_window,
                threshold=threshold,
            ),
            4,
        ),
        "precision": round(prf["precision"], 4),
        "recall": round(prf["recall"], 4),
        "f1": round(prf["f1"], 4),
        "avg_tick_latency_ms": round(float(np.mean(latencies_ms)), 3),
        "labels_used": labels_used,
    }


def _run_hybrid_engine(
    *,
    name: str,
    df: pd.DataFrame,
    warmup_rows: int,
    batch_size: int,
    drift_tick: int,
    drift_mode: DriftMode | None,
    drift_magnitude: float,
    drift_duration: int,
    detector: DetectorName,
    label_budget_ratio: float,
    sampling_strategy: SamplingStrategy,
    enable_labeling: bool,
    enable_adaptation: bool,
    exclude_features: list[str] | None,
    include_only_features: list[str] | None,
    post_drift_window: int,
    threshold: float,
    seed: int = DEFAULT_SEED,
) -> tuple[dict[str, Any], np.ndarray, np.ndarray, np.ndarray, list[int], dict[str, Any]]:
    """Run TwinHybridEngine with optional honest budgeted analyst labeling."""
    effective_budget = label_budget_ratio if enable_labeling else 0.01
    engine = TwinHybridEngine(
        dataframe=df,
        warmup_rows=warmup_rows,
        batch_size=batch_size,
        label_budget_ratio=effective_budget,
        detector=detector,
        sampling_strategy=sampling_strategy,
        alert_threshold=threshold,
        enable_adaptation=enable_adaptation,
        exclude_features=exclude_features,
        include_only_features=include_only_features,
        random_seed=seed,
    )
    engine.initialize_warmup()
    twin_r2 = {
        "mean_r2": round(engine.warmup_mean_r2, 4),
        "per_target": {k: round(v, 4) for k, v in engine.warmup_r2_per_target.items()},
    }

    y_lookup = df["label"].to_numpy(dtype=np.int64, copy=True)

    score_parts: list[np.ndarray] = []
    y_parts: list[np.ndarray] = []
    tick_parts: list[np.ndarray] = []
    latencies_ms: list[float] = []
    drift_ticks: list[int] = []
    labels_used = 0

    while engine.has_more:
        next_tick = engine.tick + 1
        if drift_mode is not None and next_tick == drift_tick:
            engine.inject_drift(
                drift_mode,
                magnitude=drift_magnitude,
                duration_ticks=drift_duration,
            )

        res = engine.step_batch()
        latencies_ms.append(res.metrics.latency_ms)
        if res.drift_update.drift_detected:
            drift_ticks.append(res.tick)

        batch_labels = y_lookup[res.start_index : res.end_index]
        score_parts.append(res.hybrid_scores)
        y_parts.append(batch_labels)
        tick_parts.append(np.full(res.batch_size, res.tick, dtype=np.int64))

        if enable_labeling and res.newly_enqueued:
            for item in res.newly_enqueued:
                gt_int = int(y_lookup[item.flow_index])
                gt_label: TriageLabel = "attack" if gt_int == 1 else "normal"
                engine.submit_label(item.id, gt_label)
                labels_used += 1

    y_true = np.concatenate(y_parts)
    y_score = np.concatenate(score_parts)
    ticks = np.concatenate(tick_parts)
    prf = compute_precision_recall_f1(y_true, y_score, threshold=threshold)
    delay = (
        compute_drift_detection_delay(drift_ticks, drift_tick)
        if drift_mode is not None
        else None
    )
    late_window_fpr = compute_post_drift_fpr(
        y_true,
        y_score,
        ticks,
        drift_tick=drift_tick + 20,
        window_ticks=80,
        threshold=threshold,
    )

    metrics = {
        "model": name,
        "pr_auc": round(compute_pr_auc(y_true, y_score), 4),
        "overall_fpr": round(compute_fpr(y_true, y_score, threshold=threshold), 4),
        "post_drift_fpr": round(
            compute_post_drift_fpr(
                y_true,
                y_score,
                ticks,
                drift_tick=drift_tick,
                window_ticks=post_drift_window,
                threshold=threshold,
            ),
            4,
        ),
        "late_window_fpr": round(late_window_fpr, 4),
        "precision": round(prf["precision"], 4),
        "recall": round(prf["recall"], 4),
        "f1": round(prf["f1"], 4),
        "drift_detection_delay_ticks": delay,
        "avg_tick_latency_ms": round(float(np.mean(latencies_ms)), 3),
        "labels_used": labels_used,
    }
    return metrics, y_true, y_score, ticks, drift_ticks, twin_r2


def _run_job(kwargs: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Top-level picklable worker executing either hybrid or iforest-active job."""
    key = str(kwargs.pop("_job_key"))
    kind = str(kwargs.pop("_job_kind"))
    data_path = Path(kwargs.pop("_data_path"))
    max_stream_rows = kwargs.pop("_max_stream_rows")
    warmup_rows = int(kwargs["warmup_rows"])
    df = ChronologicalPreprocessor.load_parquet(data_path)
    if max_stream_rows is not None:
        df = df.iloc[: warmup_rows + int(max_stream_rows)].reset_index(drop=True)

    t0 = time.perf_counter()
    if kind == "hybrid":
        metrics, y_true, y_score, ticks, drift_ticks, twin_r2 = _run_hybrid_engine(df=df, **kwargs)
        elapsed = time.perf_counter() - t0
        print(f"  [done] {key} ({elapsed:.1f}s, labels={metrics['labels_used']})", flush=True)
        payload: dict[str, Any] = {
            "metrics": metrics,
            "drift_ticks": drift_ticks,
            "twin_r2": twin_r2,
        }
        if key == "core:hybrid_active_1pct":
            payload["y_true"] = y_true
            payload["y_score"] = y_score
            payload["ticks"] = ticks
        return key, payload

    metrics = _run_iforest_active(df=df, **kwargs)
    elapsed = time.perf_counter() - t0
    print(f"  [done] {key} ({elapsed:.1f}s, labels={metrics['labels_used']})", flush=True)
    return key, {"metrics": metrics}


def _aggregate_seed_runs(model_name: str, runs: list[dict[str, Any]]) -> dict[str, Any]:
    def _mean_std(field: str) -> tuple[float, float]:
        vals = np.array([float(r[field]) for r in runs], dtype=np.float64)
        return round(float(np.mean(vals)), 4), round(float(np.std(vals)), 4)

    pr_m, pr_s = _mean_std("pr_auc")
    f1_m, f1_s = _mean_std("f1")
    fpr_m, fpr_s = _mean_std("overall_fpr")
    pfpr_m, pfpr_s = _mean_std("post_drift_fpr")
    return {
        "model": model_name,
        "seeds": len(runs),
        "pr_auc_mean": pr_m,
        "pr_auc_std": pr_s,
        "f1_mean": f1_m,
        "f1_std": f1_s,
        "overall_fpr_mean": fpr_m,
        "overall_fpr_std": fpr_s,
        "post_drift_fpr_mean": pfpr_m,
        "post_drift_fpr_std": pfpr_s,
    }


def _build_fpr_trajectory(
    *,
    y_true: np.ndarray,
    ticks: np.ndarray,
    series_map: dict[str, np.ndarray],
    sample_every: int = 10,
    window_ticks: int = 10,
    threshold: float = DEFAULT_THRESHOLD,
) -> list[dict[str, Any]]:
    max_tick = int(np.max(ticks)) if ticks.size > 0 else 0
    step = max(1, sample_every)
    sample_ticks = sorted({t for t in range(1, max_tick + 1) if t % step == 0 or t == 1})
    if max_tick > 0 and sample_ticks[-1] != max_tick:
        sample_ticks.append(max_tick)

    points: list[dict[str, Any]] = []
    for t in sample_ticks:
        lo = max(1, t - window_ticks + 1)
        mask = (ticks >= lo) & (ticks <= t)
        if not np.any(mask):
            continue
        point: dict[str, Any] = {"tick": int(t)}
        yt = y_true[mask]
        for key, scores in series_map.items():
            point[key] = round(compute_fpr(yt, scores[mask], threshold=threshold), 4)
        points.append(point)
    return points


def _format_markdown_tables(report: dict[str, Any]) -> str:
    dp = report["dataset_profile"]
    r2 = report["twin_warmup_r2"]
    lines: list[str] = [
        "# Twin-Drift Sentinel — Offline Benchmark Report",
        "",
        "## Dataset Profile",
        f"- **Dataset rows**: {dp['dataset_rows']}",
        f"- **Warmup rows**: {dp['warmup_rows']}",
        f"- **Stream rows**: {dp['stream_rows']} ({dp['stream_ticks']} ticks)",
        f"- **Attack ratio**: {dp['attack_ratio']:.4f}",
        f"- **Drift injection tick**: {dp['drift_injection_tick']}",
        f"- **Attack categories**: {json.dumps(dp['attack_categories'])}",
        "",
        "## Core Model Comparison (load_surge drift, mag=2.5, dur=25)",
        "| Model | PR-AUC | Overall FPR | Post-Drift FPR | Precision | Recall | F1 | "
        "Drift Delay | Latency (ms) | Labels |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in report["model_comparison"]:
        delay = (
            str(row["drift_detection_delay_ticks"])
            if row["drift_detection_delay_ticks"] is not None
            else "—"
        )
        lines.append(
            f"| {row['model']} | {row['pr_auc']:.4f} | {row['overall_fpr']:.4f} | "
            f"{row['post_drift_fpr']:.4f} | {row['precision']:.4f} | {row['recall']:.4f} | "
            f"{row['f1']:.4f} | {delay} | {row['avg_tick_latency_ms']:.3f} | "
            f"{row['labels_used']} |"
        )

    lines.extend(
        [
            "",
            "## Matched 1% Active-Learning & TTL Shortcut Ablation (3 Seeds: 42, 43, 44)",
            "| Model | PR-AUC (mean ± std) | F1 (mean ± std) | Overall FPR | Post-Drift FPR |",
            "| --- | ---: | ---: | ---: | ---: |",
        ]
    )
    for row in report["matched_ablation"]:
        lines.append(
            f"| {row['model']} | {row['pr_auc_mean']:.4f} ± {row['pr_auc_std']:.4f} | "
            f"{row['f1_mean']:.4f} ± {row['f1_std']:.4f} | "
            f"{row['overall_fpr_mean']:.4f} ± {row['overall_fpr_std']:.4f} | "
            f"{row['post_drift_fpr_mean']:.4f} ± {row['post_drift_fpr_std']:.4f} |"
        )

    lines.extend(
        [
            "",
            "## Adaptation On vs. Off Ablation (0 labels, seed=42, load_surge)",
            "| Mode | PR-AUC | Overall FPR | Post-Drift FPR | Late-Window FPR (t+20..t+100) |",
            "| --- | ---: | ---: | ---: | ---: |",
        ]
    )
    for row in report["adaptation_ablation"]:
        lines.append(
            f"| {row['mode']} | {row['pr_auc']:.4f} | {row['overall_fpr']:.4f} | "
            f"{row['post_drift_fpr']:.4f} | {row['late_window_fpr']:.4f} |"
        )

    lines.extend(
        [
            "",
            "## No-Injection Control (0 labels, seed=42, unperturbed stream)",
            "| Detector | Control Alarm Ticks | Alarms >= Drift Tick | Overall FPR |",
            "| --- | --- | ---: | ---: |",
        ]
    )
    for row in report["no_injection_control"]:
        ticks_str = ", ".join(str(t) for t in row["control_alarm_ticks"]) or "none"
        lines.append(
            f"| {row['detector']} | [{ticks_str}] | "
            f"{row['alarms_at_or_after_drift_tick']} | {row['overall_fpr']:.4f} |"
        )

    lines.extend(
        [
            "",
            f"## Behavioral Twin Warmup R² (Mean = {r2['mean_r2']:.4f})",
            "| Target Feature | Warmup OOS R² |",
            "| --- | ---: |",
        ]
    )
    for feat, val in r2["per_target"].items():
        lines.append(f"| {feat} | {val:.4f} |")

    return "\n".join(lines)


def run_benchmark_suite(
    *,
    data_path: Path = DEFAULT_DATA_PATH,
    output_path: Path = DEFAULT_OUTPUT_PATH,
    warmup_rows: int = DEFAULT_WARMUP_ROWS,
    batch_size: int = DEFAULT_BATCH_SIZE,
    drift_tick: int = DEFAULT_DRIFT_TICK,
    max_stream_rows: int | None = None,
    persist_db: bool = False,
    db_path: Path | None = None,
    workers: int = 1,
    seed: int = DEFAULT_SEED,
) -> dict[str, Any]:
    """Execute the full honest offline benchmark and ablation suite."""
    df = ChronologicalPreprocessor.load_parquet(data_path)
    if max_stream_rows is not None:
        df = df.iloc[: warmup_rows + max_stream_rows].reset_index(drop=True)

    if len(df) <= warmup_rows:
        raise ValueError(f"Dataset ({len(df)} rows) must exceed warmup_rows={warmup_rows}.")

    stream_rows = len(df) - warmup_rows
    stream_ticks = int(np.ceil(stream_rows / batch_size))
    effective_drift_tick = (
        min(drift_tick, max(1, stream_ticks // 2)) if drift_tick >= stream_ticks else drift_tick
    )

    cat_counts = {str(k): int(v) for k, v in df["attack_cat"].value_counts().items()}
    dataset_profile = {
        "dataset_rows": int(len(df)),
        "warmup_rows": int(warmup_rows),
        "stream_rows": int(stream_rows),
        "stream_ticks": int(stream_ticks),
        "attack_ratio": round(float(np.mean(df["label"].to_numpy(dtype=np.float64))), 4),
        "attack_categories": cat_counts,
        "drift_injection_tick": int(effective_drift_tick),
    }

    df_warmup = df.iloc[:warmup_rows]
    y_true_base, ticks_base, load_surge_batches = _build_stream_batches_with_drift(
        df,
        warmup_rows=warmup_rows,
        batch_size=batch_size,
        drift_tick=effective_drift_tick,
        drift_mode="load_surge",
        drift_magnitude=DEFAULT_DRIFT_MAGNITUDE,
        drift_duration=DEFAULT_DRIFT_DURATION,
        seed=seed,
    )

    print(
        f"Running benchmark suite on {len(df)} rows "
        f"(warmup={warmup_rows}, stream={stream_rows}, ticks={stream_ticks}, workers={workers})",
        flush=True,
    )

    # 1. Static Baselines (load_surge drift).
    t0 = time.perf_counter()
    if_metrics, if_scores = _run_static_baseline(
        name="isolation_forest",
        model=IsolationForestBaseline(random_state=seed),
        df_warmup=df_warmup,
        batches=load_surge_batches,
        y_true=y_true_base,
        ticks=ticks_base,
        drift_tick=effective_drift_tick,
        post_drift_window=DEFAULT_POST_DRIFT_WINDOW,
        threshold=DEFAULT_THRESHOLD,
    )
    print(f"  [done] isolation_forest ({time.perf_counter() - t0:.1f}s)", flush=True)

    t0 = time.perf_counter()
    db_metrics, db_scores = _run_static_baseline(
        name="static_dbscan",
        model=StaticDBSCANBaseline(random_state=seed),
        df_warmup=df_warmup,
        batches=load_surge_batches,
        y_true=y_true_base,
        ticks=ticks_base,
        drift_tick=effective_drift_tick,
        post_drift_window=DEFAULT_POST_DRIFT_WINDOW,
        threshold=DEFAULT_THRESHOLD,
    )
    print(f"  [done] static_dbscan ({time.perf_counter() - t0:.1f}s)", flush=True)

    common: dict[str, Any] = {
        "_data_path": str(data_path),
        "_max_stream_rows": max_stream_rows,
        "warmup_rows": warmup_rows,
        "batch_size": batch_size,
        "drift_tick": effective_drift_tick,
        "drift_magnitude": DEFAULT_DRIFT_MAGNITUDE,
        "drift_duration": DEFAULT_DRIFT_DURATION,
        "post_drift_window": DEFAULT_POST_DRIFT_WINDOW,
        "threshold": DEFAULT_THRESHOLD,
    }
    hyb_defaults: dict[str, Any] = {
        **common,
        "_job_kind": "hybrid",
        "detector": "adwin",
        "label_budget_ratio": 0.01,
        "sampling_strategy": "uncertainty",
        "enable_labeling": False,
        "enable_adaptation": True,
        "exclude_features": None,
        "include_only_features": None,
        "seed": seed,
    }

    jobs: list[dict[str, Any]] = [
        {
            **hyb_defaults,
            "_job_key": "core:hybrid_unsupervised",
            "name": "hybrid_unsupervised",
            "drift_mode": "load_surge",
        },
        {
            **hyb_defaults,
            "_job_key": "core:hybrid_active_1pct",
            "name": "hybrid_active_1pct",
            "drift_mode": "load_surge",
            "enable_labeling": True,
        },
        # Drift detector comparison.
        {
            **hyb_defaults,
            "_job_key": "drift:load_surge:kswin",
            "name": "load_surge_kswin",
            "drift_mode": "load_surge",
            "detector": "kswin",
        },
        {
            **hyb_defaults,
            "_job_key": "drift:covariate:adwin",
            "name": "covariate_adwin",
            "drift_mode": "covariate",
            "detector": "adwin",
        },
        {
            **hyb_defaults,
            "_job_key": "drift:covariate:kswin",
            "name": "covariate_kswin",
            "drift_mode": "covariate",
            "detector": "kswin",
        },
        # Adaptation On vs Off (reuses core:hybrid_unsupervised for On).
        {
            **hyb_defaults,
            "_job_key": "adapt:off",
            "name": "hybrid_unsupervised_no_adapt",
            "drift_mode": "load_surge",
            "enable_adaptation": False,
        },
        # No-Injection Control (ADWIN & KSWIN).
        {
            **hyb_defaults,
            "_job_key": "control:adwin",
            "name": "control_adwin",
            "drift_mode": None,
            "detector": "adwin",
        },
        {
            **hyb_defaults,
            "_job_key": "control:kswin",
            "name": "control_kswin",
            "drift_mode": None,
            "detector": "kswin",
        },
    ]

    # Label budget ablation (0.5%, 1.0%, 2.0% x uncertainty/random).
    for budget in (0.005, 0.01, 0.02):
        for strategy in ("uncertainty", "random"):
            if budget == 0.01 and strategy == "uncertainty":
                continue
            jobs.append(
                {
                    **hyb_defaults,
                    "_job_key": f"ablation:{budget}:{strategy}",
                    "name": f"hybrid_{strategy}_{budget * 100:.1f}pct",
                    "drift_mode": "load_surge",
                    "label_budget_ratio": budget,
                    "sampling_strategy": strategy,
                    "enable_labeling": True,
                }
            )

    # Matched 1% Active-Learning & TTL Shortcut Ablation (3 seeds).
    for s in MATCHED_SEEDS:
        if s != seed:
            jobs.append(
                {
                    **hyb_defaults,
                    "_job_key": f"matched:hybrid_active_1pct:{s}",
                    "name": "hybrid_active_1pct",
                    "drift_mode": "load_surge",
                    "enable_labeling": True,
                    "seed": s,
                }
            )
        jobs.append(
            {
                **hyb_defaults,
                "_job_key": f"matched:hybrid_active_1pct_no_ttl:{s}",
                "name": "hybrid_active_1pct_no_ttl",
                "drift_mode": "load_surge",
                "enable_labeling": True,
                "exclude_features": TTL_FEATURES,
                "seed": s,
            }
        )
        jobs.append(
            {
                **common,
                "_job_kind": "iforest_active",
                "_job_key": f"matched:iforest_active_1pct_raw:{s}",
                "name": "iforest_active_1pct_raw",
                "drift_mode": "load_surge",
                "budget_ratio": 0.01,
                "exclude_features": None,
                "include_only_features": None,
                "seed": s,
            }
        )
        jobs.append(
            {
                **common,
                "_job_kind": "iforest_active",
                "_job_key": f"matched:iforest_active_1pct_no_ttl:{s}",
                "name": "iforest_active_1pct_no_ttl",
                "drift_mode": "load_surge",
                "budget_ratio": 0.01,
                "exclude_features": TTL_FEATURES,
                "include_only_features": None,
                "seed": s,
            }
        )
        jobs.append(
            {
                **common,
                "_job_kind": "iforest_active",
                "_job_key": f"matched:iforest_active_1pct_ttl_only:{s}",
                "name": "iforest_active_1pct_ttl_only",
                "drift_mode": "load_surge",
                "budget_ratio": 0.01,
                "exclude_features": None,
                "include_only_features": TTL_FEATURES,
                "seed": s,
            }
        )

    results_by_key: dict[str, dict[str, Any]] = {}
    if workers > 1 and len(jobs) > 1:
        max_w = min(workers, len(jobs), os.cpu_count() or 1)
        with ProcessPoolExecutor(max_workers=max_w) as pool:
            futures = [pool.submit(_run_job, dict(j)) for j in jobs]
            for fut in as_completed(futures):
                key, payload = fut.result()
                results_by_key[key] = payload
    else:
        for job in jobs:
            key, payload = _run_job(dict(job))
            results_by_key[key] = payload

    hyb_unsup = results_by_key["core:hybrid_unsupervised"]
    hyb_1pct = results_by_key["core:hybrid_active_1pct"]
    hyb_unsup_metrics = hyb_unsup["metrics"]
    hyb_1pct_metrics = hyb_1pct["metrics"]
    twin_warmup_r2 = hyb_1pct["twin_r2"]

    def _strip_late(m: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in m.items() if k != "late_window_fpr"}

    model_comparison = [
        if_metrics,
        db_metrics,
        _strip_late(hyb_unsup_metrics),
        _strip_late(hyb_1pct_metrics),
    ]

    # Drift Detector Comparison.
    drift_comparison: list[dict[str, Any]] = []
    scenarios: list[Literal["load_surge", "covariate"]] = ["load_surge", "covariate"]
    detectors: list[DetectorName] = ["adwin", "kswin"]
    for scenario in scenarios:
        for det in detectors:
            res = hyb_unsup if (scenario == "load_surge" and det == "adwin") else results_by_key[
                f"drift:{scenario}:{det}"
            ]
            det_ticks = res["drift_ticks"]
            false_pre = sum(1 for t in det_ticks if t < effective_drift_tick)
            drift_comparison.append(
                {
                    "scenario": scenario,
                    "detector": det,
                    "drift_detection_delay_ticks": compute_drift_detection_delay(
                        det_ticks, effective_drift_tick
                    ),
                    "false_drift_alarms_pre_injection": int(false_pre),
                    "post_drift_fpr": res["metrics"]["post_drift_fpr"],
                }
            )

    # Budget & Sampling Ablation.
    budget_ablation: list[dict[str, Any]] = []
    for budget in (0.005, 0.01, 0.02):
        for strategy in ("uncertainty", "random"):
            ab_metrics = (
                hyb_1pct_metrics
                if (budget == 0.01 and strategy == "uncertainty")
                else results_by_key[f"ablation:{budget}:{strategy}"]["metrics"]
            )
            budget_ablation.append(
                {
                    "budget_pct": round(budget * 100.0, 1),
                    "strategy": strategy,
                    "labels_used": ab_metrics["labels_used"],
                    "pr_auc": ab_metrics["pr_auc"],
                    "overall_fpr": ab_metrics["overall_fpr"],
                    "post_drift_fpr": ab_metrics["post_drift_fpr"],
                    "f1": ab_metrics["f1"],
                }
            )

    # Matched 1% & TTL Shortcut Ablation (3-seed mean ± std).
    matched_models = (
        "hybrid_active_1pct",
        "iforest_active_1pct_raw",
        "hybrid_active_1pct_no_ttl",
        "iforest_active_1pct_no_ttl",
        "iforest_active_1pct_ttl_only",
    )
    matched_ablation: list[dict[str, Any]] = []
    for m_name in matched_models:
        runs: list[dict[str, Any]] = []
        for s in MATCHED_SEEDS:
            if m_name == "hybrid_active_1pct" and s == seed:
                runs.append(hyb_1pct_metrics)
            else:
                runs.append(results_by_key[f"matched:{m_name}:{s}"]["metrics"])
        matched_ablation.append(_aggregate_seed_runs(m_name, runs))

    # Adaptation On vs Off Ablation.
    adapt_off_metrics = results_by_key["adapt:off"]["metrics"]
    adaptation_ablation = [
        {
            "mode": "adaptation_on",
            "enable_adaptation": True,
            "pr_auc": hyb_unsup_metrics["pr_auc"],
            "overall_fpr": hyb_unsup_metrics["overall_fpr"],
            "post_drift_fpr": hyb_unsup_metrics["post_drift_fpr"],
            "late_window_fpr": hyb_unsup_metrics["late_window_fpr"],
        },
        {
            "mode": "adaptation_off",
            "enable_adaptation": False,
            "pr_auc": adapt_off_metrics["pr_auc"],
            "overall_fpr": adapt_off_metrics["overall_fpr"],
            "post_drift_fpr": adapt_off_metrics["post_drift_fpr"],
            "late_window_fpr": adapt_off_metrics["late_window_fpr"],
        },
    ]

    # No-Injection Control.
    no_injection_control: list[dict[str, Any]] = []
    for det in ("adwin", "kswin"):
        ctrl = results_by_key[f"control:{det}"]
        alarm_ticks = [int(t) for t in ctrl["drift_ticks"]]
        no_injection_control.append(
            {
                "detector": det,
                "control_alarm_ticks": alarm_ticks,
                "alarms_at_or_after_drift_tick": int(
                    sum(1 for t in alarm_ticks if t >= effective_drift_tick)
                ),
                "overall_fpr": ctrl["metrics"]["overall_fpr"],
            }
        )

    # FPR Trajectory.
    sample_every = max(1, min(10, stream_ticks // 20 or 1))
    fpr_trajectory = _build_fpr_trajectory(
        y_true=hyb_1pct["y_true"],
        ticks=hyb_1pct["ticks"],
        series_map={
            "isolation_forest": if_scores,
            "static_dbscan": db_scores,
            "hybrid_active_1pct": hyb_1pct["y_score"],
        },
        sample_every=sample_every,
        window_ticks=sample_every,
        threshold=DEFAULT_THRESHOLD,
    )

    config = {
        "data_path": _relative_data_path(data_path),
        "warmup_rows": warmup_rows,
        "batch_size": batch_size,
        "drift_tick": effective_drift_tick,
        "drift_magnitude": DEFAULT_DRIFT_MAGNITUDE,
        "drift_duration": DEFAULT_DRIFT_DURATION,
        "post_drift_window_ticks": DEFAULT_POST_DRIFT_WINDOW,
        "threshold": DEFAULT_THRESHOLD,
        "max_stream_rows": max_stream_rows,
        "seed": seed,
        "matched_seeds": list(MATCHED_SEEDS),
    }
    created_at = datetime.now(UTC).isoformat()
    run_id = f"bench-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}"

    report: dict[str, Any] = {
        "run_id": run_id,
        "created_at": created_at,
        "config": config,
        "dataset_profile": dataset_profile,
        "model_comparison": model_comparison,
        "drift_comparison": drift_comparison,
        "budget_ablation": budget_ablation,
        "matched_ablation": matched_ablation,
        "adaptation_ablation": adaptation_ablation,
        "no_injection_control": no_injection_control,
        "twin_warmup_r2": twin_warmup_r2,
        "fpr_trajectory": fpr_trajectory,
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    if persist_db:
        store = SentinelStore(db_path or settings.db_path)
        store.init_db()
        store.save_benchmark_run(
            run_id=run_id,
            config=config,
            results=report,
            created_at=created_at,
        )

    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Twin-Drift Sentinel offline benchmarks.")
    parser.add_argument("--data-path", type=Path, default=DEFAULT_DATA_PATH)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH)
    parser.add_argument("--warmup-rows", type=int, default=DEFAULT_WARMUP_ROWS)
    parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE)
    parser.add_argument("--drift-tick", type=int, default=DEFAULT_DRIFT_TICK)
    parser.add_argument("--max-stream-rows", type=int, default=None)
    parser.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1))
    parser.add_argument("--persist-db", action="store_true")
    args = parser.parse_args()

    report = run_benchmark_suite(
        data_path=args.data_path,
        output_path=args.output,
        warmup_rows=args.warmup_rows,
        batch_size=args.batch_size,
        drift_tick=args.drift_tick,
        max_stream_rows=args.max_stream_rows,
        persist_db=args.persist_db,
        workers=max(1, args.workers),
    )
    print(_format_markdown_tables(report))
    print(f"\nSaved benchmark artifact to {_relative_data_path(args.output)}")
    if args.persist_db:
        db_rel = _relative_data_path(settings.db_path)
        print(f"Persisted benchmark run '{report['run_id']}' to {db_rel}")


if __name__ == "__main__":
    main()
