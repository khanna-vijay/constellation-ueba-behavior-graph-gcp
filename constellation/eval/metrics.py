"""Interval estimates for small-sample detection metrics."""

from __future__ import annotations

import math

import numpy as np


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float, float]:
    """(point, low, high) Wilson score interval. ``n == 0`` gives (nan, 0, 1)."""
    if n == 0:
        return float("nan"), 0.0, 1.0
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return p, max(0.0, c - h), min(1.0, c + h)


def bootstrap_median(values: list[float], n_boot: int = 2000, alpha: float = 0.05,
                     seed: int = 0) -> tuple[float, float, float]:
    """(median, low, high) percentile-bootstrap interval for the median."""
    if not values:
        return float("nan"), float("nan"), float("nan")
    v = np.asarray(values, dtype=float)
    rng = np.random.default_rng(seed)
    meds = np.median(rng.choice(v, size=(n_boot, len(v)), replace=True), axis=1)
    lo, hi = np.quantile(meds, [alpha / 2, 1 - alpha / 2])
    return float(np.median(v)), float(lo), float(hi)


def fmt_ci(t: tuple[float, float, float], digits: int = 2) -> str:
    p, lo, hi = t
    return "n/a" if math.isnan(p) else f"{p:.{digits}f} [{lo:.{digits}f}, {hi:.{digits}f}]"
