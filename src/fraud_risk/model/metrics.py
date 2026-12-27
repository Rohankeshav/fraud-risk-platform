"""Precision, recall, and PR-AUC for an imbalanced fraud label."""

from dataclasses import dataclass

import numpy as np
from sklearn.metrics import average_precision_score, precision_score, recall_score


@dataclass(frozen=True)
class SplitMetrics:
    """Metrics on one labeled slice, at one decision threshold."""

    row_count: int
    fraud_count: int
    threshold: float
    precision: float
    recall: float
    pr_auc: float
    flagged_count: int


def evaluate_scores(
    labels: np.ndarray,
    scores: np.ndarray,
    threshold: float,
) -> SplitMetrics:
    """Score a slice. ``scores`` are fraud probabilities or a rules score."""
    if labels.shape != scores.shape:
        raise ValueError("labels and scores must have the same length")
    if labels.size == 0:
        raise ValueError("cannot evaluate an empty slice")
    predicted = scores >= threshold
    fraud_count = int(labels.sum())
    # A slice with no positive labels has no defined PR-AUC. Report 0 and
    # leave fraud_count at 0 so the model card shows why.
    pr_auc = float(average_precision_score(labels, scores)) if fraud_count else 0.0
    return SplitMetrics(
        row_count=int(labels.size),
        fraud_count=fraud_count,
        threshold=float(threshold),
        precision=float(precision_score(labels, predicted, zero_division=0)),
        recall=float(recall_score(labels, predicted, zero_division=0)),
        pr_auc=pr_auc,
        flagged_count=int(predicted.sum()),
    )


def choose_threshold(labels: np.ndarray, scores: np.ndarray) -> float:
    """Pick the threshold with the best F1 on the validation slice.

    Candidate thresholds are the distinct validation scores. Ties keep the
    higher threshold, which flags fewer events. If validation has no fraud,
    the threshold stays 0.5 and the model card records that choice.
    """
    if int(labels.sum()) == 0:
        return 0.5
    best_threshold = 0.5
    best_f1 = -1.0
    for threshold in sorted({float(score) for score in scores}, reverse=True):
        predicted = scores >= threshold
        true_positive = int(np.logical_and(predicted, labels == 1).sum())
        flagged = int(predicted.sum())
        fraud_count = int(labels.sum())
        precision = true_positive / flagged if flagged else 0.0
        recall = true_positive / fraud_count if fraud_count else 0.0
        f1 = 0.0 if precision + recall == 0 else 2 * precision * recall / (precision + recall)
        if f1 > best_f1:
            best_f1 = f1
            best_threshold = threshold
    return best_threshold
