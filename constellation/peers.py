"""Behavioral peer groups (§10.1): K-means sweep, cluster hourly stats, online deviation.

Offline stand-in for BQML ``KMEANS`` with ``standardize_features=TRUE`` and
``kmeans_init_method='KMEANS++'``; k is chosen by the lowest Davies-Bouldin index.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np

from constellation.features import HOUR, PEER_FEATURES, EntityKey, FeatureStore

# Floors keep sigma from collapsing for quiet clusters/hours.
SIGMA_FLOOR = {"events": 3.0, "share_accesses": 1.5, "bytes_out": 5e6, "distinct_hosts": 1.5}


def standardize(x: np.ndarray) -> np.ndarray:
    mu, sd = x.mean(axis=0), x.std(axis=0)
    return (x - mu) / np.where(sd > 0, sd, 1.0)


def kmeans(x: np.ndarray, k: int, rng: np.random.Generator,
           iters: int = 100) -> tuple[np.ndarray, np.ndarray]:
    """K-means with k-means++ seeding. Returns (labels, centroids)."""
    n = len(x)
    if not 1 <= k <= n:
        raise ValueError("k must be in [1, n]")
    centroids = [x[int(rng.integers(n))]]
    for _ in range(1, k):
        d2 = np.min(((x[:, None, :] - np.array(centroids)[None]) ** 2).sum(-1), axis=1)
        p = d2 / d2.sum() if d2.sum() > 0 else np.full(n, 1 / n)
        centroids.append(x[int(rng.choice(n, p=p))])
    c = np.array(centroids, dtype=float)
    labels = np.zeros(n, dtype=int)
    for i in range(iters):
        new = ((x[:, None, :] - c[None]) ** 2).sum(-1).argmin(axis=1)
        if i and np.array_equal(new, labels):
            break
        labels = new
        for j in range(k):
            if np.any(labels == j):
                c[j] = x[labels == j].mean(axis=0)
    return labels, c


def davies_bouldin(x: np.ndarray, labels: np.ndarray, centroids: np.ndarray) -> float:
    ks = [j for j in range(len(centroids)) if np.any(labels == j)]
    if len(ks) < 2:
        return float("inf")
    s = {j: np.linalg.norm(x[labels == j] - centroids[j], axis=1).mean() for j in ks}
    worst = []
    for i in ks:
        worst.append(max((s[i] + s[j]) / max(np.linalg.norm(centroids[i] - centroids[j]), 1e-12)
                         for j in ks if j != i))
    return float(np.mean(worst))


def sweep(x: np.ndarray, ks: list[int], seed: int = 0) -> tuple[int, np.ndarray, dict[int, float]]:
    """Fit each k, pick the lowest Davies-Bouldin index. Returns (k, labels, scores)."""
    xs = standardize(x)
    scores, fits = {}, {}
    for k in ks:
        if k >= len(xs):
            continue
        labels, c = kmeans(xs, k, np.random.default_rng(seed + k))
        scores[k], fits[k] = davies_bouldin(xs, labels, c), labels
    best = min(scores, key=scores.get)
    return best, fits[best], scores


@dataclass
class Deviation:
    feature: str
    value: float
    mu: float
    sigma: float
    cluster: int
    hour: int

    @property
    def z(self) -> float:
        return (self.value - self.mu) / self.sigma


@dataclass
class PeerModel:
    """Peer assignments plus per-(cluster, hour-of-day) mean/sigma of current-hour features."""

    k: int
    assignment: dict[EntityKey, int]
    stats: dict[tuple[int, int], dict[str, tuple[float, float]]] = field(default_factory=dict)
    db_scores: dict[int, float] = field(default_factory=dict)

    def deviations(self, key: EntityKey, row_vec: dict[str, float], ts: int,
                   z_threshold: float = 3.0, min_delta: dict[str, float] | None = None) -> list[Deviation]:
        cluster = self.assignment.get(key)
        if cluster is None:
            return []
        hour = (ts // HOUR) % 24
        stats = self.stats.get((cluster, hour)) or self.stats.get((cluster, -1))
        if not stats:
            return []
        out = []
        for f in PEER_FEATURES:
            mu, sigma = stats[f]
            d = Deviation(f, row_vec[f], mu, sigma, cluster, hour)
            if d.z > z_threshold and d.value - mu >= (min_delta or {}).get(f, 0.0):
                out.append(d)
        return sorted(out, key=lambda d: -d.z)


def fit_peers(store: FeatureStore, entities: list[EntityKey], start: int, end: int,
              offsets: dict[EntityKey, int] | None = None, ks: list[int] | None = None,
              seed: int = 0, min_samples: int = 8) -> PeerModel:
    """Nightly job equivalent: fingerprint -> K-means sweep -> ``cluster_hourly_stats``."""
    offsets = offsets or {}
    keys, rows = [], []
    for key in entities:
        fp = store.fingerprint(key, start, end, offsets.get(key, 0))
        if fp is not None:
            keys.append(key)
            rows.append(fp)
    x = np.log1p(np.array(rows))   # heavy-tailed counts and bytes
    ks = ks or [k for k in (4, 6, 8, 12, 16, 24, 32, 40) if k <= max(2, len(keys) // 6)] or [2]
    k, labels, scores = sweep(x, ks, seed)
    model = PeerModel(k, {key: int(c) for key, c in zip(keys, labels, strict=True)}, db_scores=scores)

    samples: dict[tuple[int, int], dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for key, cluster in model.assignment.items():
        for t, r in store.hourly_rows(key, start, end):
            vec = r.peer_vector()
            for bucket in ((cluster, (t // HOUR) % 24), (cluster, -1)):
                for f in PEER_FEATURES:
                    samples[bucket][f].append(vec[f])
    for bucket, feats in samples.items():
        if len(feats["events"]) < min_samples and bucket[1] != -1:
            continue
        model.stats[bucket] = {
            f: (float(np.mean(v)), max(float(np.std(v)), SIGMA_FLOOR[f])) for f, v in feats.items()
        }
    return model
