"""Per-entity time-series anomaly scoring (§10.2).

``AnomalyScorer`` mirrors the shape of ``AI.DETECT_ANOMALIES``: a history series
and target points in, ``is_anomaly`` / ``anomaly_probability`` / bounds out. The
offline implementation is a robust z-score model (median and MAD) calibrated so
that ``anomaly_probability > 0.95`` corresponds to ``z > z_at_threshold``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Protocol

import numpy as np


@dataclass(frozen=True, slots=True)
class AnomalyPoint:
    value: float
    is_anomaly: bool
    anomaly_probability: float
    lower_bound: float
    upper_bound: float


@dataclass(frozen=True, slots=True)
class Baseline:
    center: float
    scale: float


class AnomalyScorer(Protocol):
    def fit(self, history: np.ndarray, floor: float | None = None) -> Baseline | None: ...

    def score(self, baseline: Baseline, value: float) -> AnomalyPoint: ...


def _phi(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


@dataclass
class RobustZScorer:
    """Deterministic stand-in for TimesFM. Upper-tail only: drops are not risky here."""

    z_at_threshold: float = 4.0
    prob_threshold: float = 0.95
    min_history: int = 24
    abs_floor: float = 1.0
    rel_floor: float = 0.25

    def fit(self, history: np.ndarray, floor: float | None = None) -> Baseline | None:
        if len(history) < self.min_history:
            return None
        med = float(np.median(history))
        mad = float(np.median(np.abs(history - med))) * 1.4826
        return Baseline(med, max(mad, self.rel_floor * abs(med), self.abs_floor if floor is None else floor))

    def score(self, baseline: Baseline, value: float) -> AnomalyPoint:
        z = (value - baseline.center) / baseline.scale
        prob = _phi(z - self.z_at_threshold + 1.6449)
        band = self.z_at_threshold * baseline.scale
        return AnomalyPoint(value, prob > self.prob_threshold, prob,
                            baseline.center - band, baseline.center + band)

    def detect(self, history: np.ndarray, target: np.ndarray) -> list[AnomalyPoint]:
        base = self.fit(np.asarray(history, dtype=float))
        return [] if base is None else [self.score(base, float(v)) for v in target]
