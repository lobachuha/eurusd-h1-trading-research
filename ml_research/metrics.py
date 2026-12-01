"""Small dependency-free probability metrics for fixed [-1, 0, 1] classes."""

from __future__ import annotations

import math
from typing import Sequence


CLASSES = (-1, 0, 1)


def _average_precision(labels: Sequence[int], scores: Sequence[float], positive: int) -> float | None:
    relevant = sum(label == positive for label in labels)
    if not relevant:
        return None
    ranked = sorted(zip(scores, labels), key=lambda item: item[0], reverse=True)
    found = 0
    precision_sum = 0.0
    for index, (_, label) in enumerate(ranked, start=1):
        if label == positive:
            found += 1
            precision_sum += found / index
    return precision_sum / relevant


def evaluate_probabilities(
    labels: Sequence[int], probability_rows: Sequence[Sequence[float]],
) -> dict[str, float | int | None]:
    """Return accuracy, multiclass log loss/Brier, and macro one-vs-rest AP."""
    if not labels or len(labels) != len(probability_rows):
        raise ValueError("labels and probability rows must be non-empty and aligned")
    if any(label not in CLASSES for label in labels):
        raise ValueError("labels must use the fixed classes -1, 0, 1")
    probabilities = []
    for row in probability_rows:
        if len(row) != len(CLASSES) or any(not math.isfinite(value) or value < 0 for value in row):
            raise ValueError("each probability row must contain three finite non-negative values")
        total = sum(row)
        if abs(total - 1.0) > 1e-5:
            raise ValueError("probabilities in each row must sum to 1")
        probabilities.append([value / total for value in row])

    index_by_class = {label: index for index, label in enumerate(CLASSES)}
    eps = 1e-15
    log_loss = -sum(math.log(max(probabilities[i][index_by_class[label]], eps))
                    for i, label in enumerate(labels)) / len(labels)
    brier = sum(
        sum((probabilities[i][index] - (index == index_by_class[label])) ** 2
            for index in range(len(CLASSES)))
        for i, label in enumerate(labels)
    ) / len(labels)
    accuracy = sum(
        CLASSES[max(range(len(CLASSES)), key=lambda index: probabilities[row][index])] == label
        for row, label in enumerate(labels)
    ) / len(labels)
    average_precisions = [
        value for index, label in enumerate(CLASSES)
        if (value := _average_precision(labels, [row[index] for row in probabilities], label)) is not None
    ]
    return {
        "samples": len(labels),
        "accuracy": accuracy,
        "log_loss": log_loss,
        "brier_score": brier,
        "macro_average_precision": sum(average_precisions) / len(average_precisions),
    }
