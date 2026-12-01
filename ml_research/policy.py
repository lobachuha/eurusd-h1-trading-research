"""Translate calibrated model probabilities into filter or standalone entries."""

from __future__ import annotations

import math
from typing import Sequence


def select_action(
    mode: str,
    probabilities: Sequence[float],
    min_confidence: float,
    baseline_signal: int = 0,
) -> int:
    """Return -1/0/1 using the frozen short/flat/long class order.

    Thresholds are supplied by the development-fold calibration artifact; the
    holdout is never used to choose them.
    """
    if mode not in ("filter", "standalone"):
        raise ValueError("mode must be 'filter' or 'standalone'")
    if baseline_signal not in (-1, 0, 1):
        raise ValueError("baseline_signal must be -1, 0, or 1")
    if not math.isfinite(min_confidence) or not 0.0 <= min_confidence <= 1.0:
        raise ValueError("min_confidence must be between 0 and 1")
    if len(probabilities) != 3 or any(not math.isfinite(value) or value < 0 for value in probabilities):
        raise ValueError("probabilities must contain three finite non-negative values")
    if abs(sum(probabilities) - 1.0) > 1e-5:
        raise ValueError("probabilities must sum to 1")

    p_short, p_flat, p_long = probabilities
    if mode == "filter":
        if baseline_signal == 1 and p_long >= min_confidence and p_long > max(p_flat, p_short):
            return 1
        if baseline_signal == -1 and p_short >= min_confidence and p_short > max(p_flat, p_long):
            return -1
        return 0

    if p_long >= min_confidence and p_long > max(p_flat, p_short):
        return 1
    if p_short >= min_confidence and p_short > max(p_flat, p_long):
        return -1
    return 0
