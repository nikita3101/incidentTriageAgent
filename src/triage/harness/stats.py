"""Small, dependency-free statistics: means and bootstrap confidence intervals."""

from __future__ import annotations

import random
from collections.abc import Sequence


def bootstrap_ci(
    values: Sequence[float], n_resamples: int = 1000, seed: int = 0, alpha: float = 0.05
) -> tuple[float, float, float] | None:
    """(mean, low, high) by the percentile bootstrap over cases. None for an empty sample."""
    if not values:
        return None
    n = len(values)
    mean = sum(values) / n
    if n == 1 or all(v == values[0] for v in values):
        return mean, mean, mean
    rng = random.Random(seed)
    means = sorted(sum(rng.choices(values, k=n)) / n for _ in range(n_resamples))
    lo = means[int((alpha / 2) * n_resamples)]
    hi = means[min(n_resamples - 1, int((1 - alpha / 2) * n_resamples))]
    return mean, lo, hi
