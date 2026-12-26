"""Reproducible offline benchmark and ablation harness for Twin-Drift Sentinel."""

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
from src.engine.active_learner import SamplingStrategy, TriageLabel  # noqa: E402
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


def _build_stream_batches_with_drift(
    df: pd.DataFrame,
    *,
    warmup_rows: int,
    batch_size: int,
    drift_tick: int,
    drift_mode: DriftMode,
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
        if tick == drift_tick:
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


def _run_hybrid_engine(
    *,
    name: str,
    df: pd.DataFrame,
    warmup_rows: int,
    batch_size: int,
    drift_tick: int,
    drift_mode: DriftMode,
    drift_magnitude: float,
    drift_duration: int,
    detector: DetectorName,
    label_budget_ratio: float,
    sampling_strategy: SamplingStrategy,
    enable_labeling: bool,
    post_drift_window: int,
    threshold: float,
    seed: int = DEFAULT_SEED,
) -> tuple[dict[str, Any], np.ndarray, np.ndarray, np.ndarray, list[int]]:
    """Run TwinHybridEngine with optional honest budgeted analyst labeling."""
    # ActiveLearner requires budget_ratio in (0, 1]; when labeling disabled we simply never submit.
    effective_budget = label_budget_ratio if enable_labeling else 0.01
    engine = TwinHybridEngine(
        dataframe=df,
        warmup_rows=warmup_rows,
        batch_size=batch_size,
        label_budget_ratio=effective_budget,
        detector=detector,
        sampling_strategy=sampling_strategy,
        alert_threshold=threshold,
        random_seed=seed,
    )
    engine.initialize_warmup()

    # Exact post-warmup label lookup strictly for honest budgeted triage simulation.
    y_lookup = df["label"].to_numpy(dtype=np.int64, copy=True)

    score_parts: list[np.ndarray] = []
    y_parts: list[np.ndarray] = []
    tick_parts: list[np.ndarray] = []
    latencies_ms: list[float] = []
    drift_ticks: list[int] = []
    labels_used = 0

    while engine.has_more:
        next_tick = engine.tick + 1
        if next_tick == drift_tick:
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

        # Honest simulated analyst: reveal ground truth ONLY for enqueued budgeted flows.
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
    delay = compute_drift_detection_delay(drift_ticks, drift_tick)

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
        "drift_detection_delay_ticks": delay,
        "avg_tick_latency_ms": round(float(np.mean(latencies_ms)), 3),
        "labels_used": labels_used,
    }
    return metrics, y_true, y_score, ticks, drift_ticks


def _run_hybrid_job(
    kwargs: dict[str, Any],
) -> tuple[str, dict[str, Any], np.ndarray, np.ndarray, np.ndarray, list[int]]:
    """Top-level picklable wrapper for parallel benchmark execution."""
    key = str(kwargs.pop("_job_key"))
    data_path = Path(kwargs.pop("_data_path"))
    max_stream_rows = kwargs.pop("_max_stream_rows")
    warmup_rows = int(kwargs["warmup_rows"])
    df = ChronologicalPreprocessor.load_parquet(data_path)
    if max_stream_rows is not None:
        df = df.iloc[: warmup_rows + int(max_stream_rows)].reset_index(drop=True)
    t0 = time.perf_counter()
    metrics, y_true, y_score, ticks, drift_ticks = _run_hybrid_engine(df=df, **kwargs)
    elapsed = time.perf_counter() - t0
    print(f"  [done] {key} ({elapsed:.1f}s, labels={metrics['labels_used']})", flush=True)
    return key, metrics, y_true, y_score, ticks, drift_ticks


def _build_fpr_trajectory(
    *,
    y_true: np.ndarray,
    ticks: np.ndarray,
    series_map: dict[str, np.ndarray],
    sample_every: int = 10,
    window_ticks: int = 10,
    threshold: float = DEFAULT_THRESHOLD,
) -> list[dict[str, Any]]:
    """Build a downsampled rolling FPR curve aligned on identical stream ticks."""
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
    """Format full dataset profile and benchmark tables as Markdown."""
    dp = report["dataset_profile"]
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
            "## Drift Detector Comparison (ADWIN vs KSWIN)",
            "| Scenario | Detector | Drift Delay (ticks) | False Alarms Pre-Drift | "
            "Post-Drift FPR |",
            "| --- | --- | ---: | ---: | ---: |",
        ]
    )
    for row in report["drift_comparison"]:
        delay = (
            str(row["drift_detection_delay_ticks"])
            if row["drift_detection_delay_ticks"] is not None
            else "—"
        )
        lines.append(
            f"| {row['scenario']} | {row['detector']} | {delay} | "
            f"{row['false_drift_alarms_pre_injection']} | {row['post_drift_fpr']:.4f} |"
        )

    lines.extend(
        [
            "",
            "## Label Budget & Sampling Ablation (0.5%, 1.0%, 2.0%)",
            "| Budget (%) | Strategy | Labels Used | PR-AUC | Overall FPR | Post-Drift FPR | F1 |",
            "| ---: | --- | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for row in report["budget_ablation"]:
        lines.append(
            f"| {row['budget_pct']:.1f}% | {row['strategy']} | {row['labels_used']} | "
            f"{row['pr_auc']:.4f} | {row['overall_fpr']:.4f} | {row['post_drift_fpr']:.4f} | "
            f"{row['f1']:.4f} |"
        )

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
    """Execute the full offline benchmark and ablation suite."""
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

    # 1. Static Baselines (standardized load_surge drift).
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

    # 2. All independent TwinHybridEngine runs (core, drift comparison, budget ablation).
    base_kwargs: dict[str, Any] = {
        "_data_path": str(data_path),
        "_max_stream_rows": max_stream_rows,
        "warmup_rows": warmup_rows,
        "batch_size": batch_size,
        "drift_tick": effective_drift_tick,
        "drift_magnitude": DEFAULT_DRIFT_MAGNITUDE,
        "drift_duration": DEFAULT_DRIFT_DURATION,
        "post_drift_window": DEFAULT_POST_DRIFT_WINDOW,
        "threshold": DEFAULT_THRESHOLD,
        "seed": seed,
    }
    jobs: list[dict[str, Any]] = [
        {
            **base_kwargs,
            "_job_key": "core:hybrid_unsupervised",
            "name": "hybrid_unsupervised",
            "drift_mode": "load_surge",
            "detector": "adwin",
            "label_budget_ratio": 0.01,
            "sampling_strategy": "uncertainty",
            "enable_labeling": False,
        },
        {
            **base_kwargs,
            "_job_key": "core:hybrid_active_1pct",
            "name": "hybrid_active_1pct",
            "drift_mode": "load_surge",
            "detector": "adwin",
            "label_budget_ratio": 0.01,
            "sampling_strategy": "uncertainty",
            "enable_labeling": True,
        },
        {
            **base_kwargs,
            "_job_key": "drift:load_surge:kswin",
            "name": "load_surge_kswin",
            "drift_mode": "load_surge",
            "detector": "kswin",
            "label_budget_ratio": 0.01,
            "sampling_strategy": "uncertainty",
            "enable_labeling": False,
        },
        {
            **base_kwargs,
            "_job_key": "drift:covariate:adwin",
            "name": "covariate_adwin",
            "drift_mode": "covariate",
            "detector": "adwin",
            "label_budget_ratio": 0.01,
            "sampling_strategy": "uncertainty",
            "enable_labeling": False,
        },
        {
            **base_kwargs,
            "_job_key": "drift:covariate:kswin",
            "name": "covariate_kswin",
            "drift_mode": "covariate",
            "detector": "kswin",
            "label_budget_ratio": 0.01,
            "sampling_strategy": "uncertainty",
            "enable_labeling": False,
        },
    ]
    for budget in (0.005, 0.01, 0.02):
        for strategy in ("uncertainty", "random"):
            if budget == 0.01 and strategy == "uncertainty":
                continue
            jobs.append(
                {
                    **base_kwargs,
                    "_job_key": f"ablation:{budget}:{strategy}",
                    "name": f"hybrid_{strategy}_{budget * 100:.1f}pct",
                    "drift_mode": "load_surge",
                    "detector": "adwin",
                    "label_budget_ratio": budget,
                    "sampling_strategy": strategy,
                    "enable_labeling": True,
                }
            )

    results_by_key: dict[
        str, tuple[dict[str, Any], np.ndarray, np.ndarray, np.ndarray, list[int]]
    ] = {}
    if workers > 1 and len(jobs) > 1:
        max_w = min(workers, len(jobs), os.cpu_count() or 1)
        with ProcessPoolExecutor(max_workers=max_w) as pool:
            futures = [pool.submit(_run_hybrid_job, dict(j)) for j in jobs]
            for fut in as_completed(futures):
                key, met, yt, ys, tk, dt = fut.result()
                results_by_key[key] = (met, yt, ys, tk, dt)
    else:
        for job in jobs:
            key, met, yt, ys, tk, dt = _run_hybrid_job(dict(job))
            results_by_key[key] = (met, yt, ys, tk, dt)

    hyb_unsup_metrics, _, _, _, hyb_unsup_drift_ticks = results_by_key["core:hybrid_unsupervised"]
    hyb_1pct_metrics, y_true_hyb, hyb_1pct_scores, ticks_hyb, _ = results_by_key[
        "core:hybrid_active_1pct"
    ]
    model_comparison = [if_metrics, db_metrics, hyb_unsup_metrics, hyb_1pct_metrics]

    # Assemble Drift Detector Comparison (ADWIN vs KSWIN on load_surge & covariate).
    drift_comparison: list[dict[str, Any]] = []
    scenarios: list[Literal["load_surge", "covariate"]] = ["load_surge", "covariate"]
    detectors: list[DetectorName] = ["adwin", "kswin"]
    for scenario in scenarios:
        for det in detectors:
            if scenario == "load_surge" and det == "adwin":
                det_metrics = hyb_unsup_metrics
                det_ticks = hyb_unsup_drift_ticks
            else:
                det_metrics, _, _, _, det_ticks = results_by_key[f"drift:{scenario}:{det}"]
            false_pre = sum(1 for t in det_ticks if t < effective_drift_tick)
            drift_comparison.append(
                {
                    "scenario": scenario,
                    "detector": det,
                    "drift_detection_delay_ticks": compute_drift_detection_delay(
                        det_ticks, effective_drift_tick
                    ),
                    "false_drift_alarms_pre_injection": int(false_pre),
                    "post_drift_fpr": det_metrics["post_drift_fpr"],
                }
            )

    # Assemble Label Budget & Sampling Ablation (0.5%, 1.0%, 2.0% x uncertainty vs random).
    budget_ablation: list[dict[str, Any]] = []
    strategies: list[SamplingStrategy] = ["uncertainty", "random"]
    for budget in (0.005, 0.01, 0.02):
        for strategy in strategies:
            if budget == 0.01 and strategy == "uncertainty":
                ab_metrics = hyb_1pct_metrics
            else:
                ab_metrics = results_by_key[f"ablation:{budget}:{strategy}"][0]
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

    # 4. FPR Trajectory (downsampled rolling curve for Tab 3 visualization).
    sample_every = max(1, min(10, stream_ticks // 20 or 1))
    fpr_trajectory = _build_fpr_trajectory(
        y_true=y_true_hyb,
        ticks=ticks_hyb,
        series_map={
            "isolation_forest": if_scores,
            "static_dbscan": db_scores,
            "hybrid_active_1pct": hyb_1pct_scores,
        },
        sample_every=sample_every,
        window_ticks=sample_every,
        threshold=DEFAULT_THRESHOLD,
    )

    config = {
        "data_path": str(data_path),
        "warmup_rows": warmup_rows,
        "batch_size": batch_size,
        "drift_tick": effective_drift_tick,
        "drift_magnitude": DEFAULT_DRIFT_MAGNITUDE,
        "drift_duration": DEFAULT_DRIFT_DURATION,
        "post_drift_window_ticks": DEFAULT_POST_DRIFT_WINDOW,
        "threshold": DEFAULT_THRESHOLD,
        "max_stream_rows": max_stream_rows,
        "seed": seed,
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
    print(f"\nSaved benchmark artifact to {args.output}")
    if args.persist_db:
        print(f"Persisted benchmark run '{report['run_id']}' to {settings.db_path}")


if __name__ == "__main__":
    main()
