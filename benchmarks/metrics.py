"""Evaluation metrics for offline anomaly detection and drift benchmarking."""

from __future__ import annotations

import numpy as np
from sklearn.metrics import average_precision_score


def compute_pr_auc(y_true: np.ndarray, y_score: np.ndarray) -> float:
    """Compute Average Precision (PR-AUC), safely returning 0.0 for degenerate labels."""
    yt = np.asarray(y_true, dtype=np.int64)
    ys = np.asarray(y_score, dtype=np.float64)
    if yt.size == 0 or yt.size != ys.size or int(np.sum(yt == 1)) == 0:
        return 0.0
    return float(average_precision_score(yt, ys))


def compute_fpr(
    y_true: np.ndarray,
    y_score: np.ndarray,
    *,
    threshold: float = 0.5,
) -> float:
    """Compute False Positive Rate: FP / (FP + TN)."""
    yt = np.asarray(y_true, dtype=np.int64)
    ys = np.asarray(y_score, dtype=np.float64)
    if yt.size == 0:
        return 0.0
    negatives = yt == 0
    neg_count = int(np.sum(negatives))
    if neg_count == 0:
        return 0.0
    preds = ys >= threshold
    fp = int(np.sum(preds & negatives))
    return float(fp / neg_count)


def compute_precision_recall_f1(
    y_true: np.ndarray,
    y_score: np.ndarray,
    *,
    threshold: float = 0.5,
) -> dict[str, float]:
    """Compute precision, recall, and F1 score at the specified decision threshold."""
    yt = np.asarray(y_true, dtype=np.int64)
    ys = np.asarray(y_score, dtype=np.float64)
    if yt.size == 0:
        return {"precision": 0.0, "recall": 0.0, "f1": 0.0}

    preds = ys >= threshold
    positives = yt == 1
    tp = int(np.sum(preds & positives))
    fp = int(np.sum(preds & ~positives))
    fn = int(np.sum(~preds & positives))

    precision = float(tp / (tp + fp)) if (tp + fp) > 0 else 0.0
    recall = float(tp / (tp + fn)) if (tp + fn) > 0 else 0.0
    f1 = (
        float(2.0 * precision * recall / (precision + recall))
        if (precision + recall) > 0.0
        else 0.0
    )
    return {"precision": precision, "recall": recall, "f1": f1}


def compute_post_drift_fpr(
    y_true: np.ndarray,
    y_score: np.ndarray,
    ticks: np.ndarray,
    *,
    drift_tick: int,
    window_ticks: int = 40,
    threshold: float = 0.5,
) -> float:
    """Compute FPR inside [drift_tick, drift_tick + window_ticks)."""
    tk = np.asarray(ticks, dtype=np.int64)
    mask = (tk >= drift_tick) & (tk < drift_tick + window_ticks)
    if not np.any(mask):
        return 0.0
    return compute_fpr(
        np.asarray(y_true, dtype=np.int64)[mask],
        np.asarray(y_score, dtype=np.float64)[mask],
        threshold=threshold,
    )


def compute_drift_detection_delay(
    drift_events_ticks: list[int],
    injection_tick: int,
) -> int | None:
    """Return ticks from injection until first detected drift event, or None if undetected."""
    candidates = [int(t) for t in drift_events_ticks if int(t) >= int(injection_tick)]
    if not candidates:
        return None
    return min(candidates) - int(injection_tick)
