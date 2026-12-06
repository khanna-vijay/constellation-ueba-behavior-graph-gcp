"""Offline feature store mirroring the Bigtable CMVs (§9.3).

``cmv_entity_hourly`` and ``cmv_entity_daily`` are kept as per-entity rollups keyed
by (entity type, entity id, bucket start). Distinct counts are exact sets here; the
CMV uses ``HLL_COUNT.INIT`` sketches, which only changes accuracy, not logic.
Events are filed under the primary entity and, when a source host is known, under
that host as well.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np

from constellation.schema import NormalizedEvent

HOUR, DAY = 3600, 86400
PEER_FEATURES = ("events", "share_accesses", "bytes_out", "distinct_hosts")
FINGERPRINT = (
    "avg_hourly_events", "std_hourly_events", "avg_hourly_bytes", "p95_hourly_bytes",
    "avg_failures", "distinct_hosts", "distinct_apps", "distinct_countries",
    "offhours_ratio", "vpn_ratio", "share_accesses", "uploads",
)

EntityKey = tuple[str, str]


@dataclass(slots=True)
class Rollup:
    """One CMV row: aggregates for an entity over one hour or one day."""

    events: int = 0
    bytes_out: int = 0
    failures: int = 0
    share_accesses: int = 0
    uploads: int = 0
    vpn: int = 0
    dns_bytes: int = 0
    dst_hosts: set[str] = field(default_factory=set)
    apps: set[str] = field(default_factory=set)
    countries: set[str] = field(default_factory=set)

    def add(self, ev: NormalizedEvent) -> None:
        self.events += 1
        self.bytes_out += ev.bytes_out
        self.failures += ev.outcome == "failure"
        self.share_accesses += ev.activity == "share_access"
        self.uploads += ev.activity == "upload"
        self.vpn += ev.source_type == "vpn"
        if ev.activity == "dns_query":
            self.dns_bytes += ev.bytes_out
        if ev.dst_host:
            self.dst_hosts.add(ev.dst_host)
        if ev.app:
            self.apps.add(ev.app)
        if ev.geo:
            self.countries.add(ev.geo.country)

    @property
    def distinct_hosts(self) -> int:
        return len(self.dst_hosts)

    def peer_vector(self) -> dict[str, float]:
        return {f: float(getattr(self, f)) for f in PEER_FEATURES}


class FeatureStore:
    def __init__(self) -> None:
        self.hourly: dict[EntityKey, dict[int, Rollup]] = defaultdict(dict)
        self.daily: dict[EntityKey, dict[int, Rollup]] = defaultdict(dict)

    def add(self, ev: NormalizedEvent) -> None:
        keys = [ev.primary_entity]
        if ev.src_host and ev.primary_entity != ("host", ev.src_host):
            keys.append(("host", ev.src_host))
        h, d = ev.ts - ev.ts % HOUR, ev.ts - ev.ts % DAY
        for key in keys:
            self.hourly[key].setdefault(h, Rollup()).add(ev)
            self.daily[key].setdefault(d, Rollup()).add(ev)

    def current_hour(self, key: EntityKey, ts: int) -> Rollup:
        return self.hourly[key].get(ts - ts % HOUR) or Rollup()

    def hourly_rows(self, key: EntityKey, start: int, end: int) -> list[tuple[int, Rollup]]:
        return sorted((t, r) for t, r in self.hourly.get(key, {}).items() if start <= t < end)

    def daily_series(self, key: EntityKey, metric: str, start: int, end: int) -> np.ndarray:
        """Dense daily series (zeros for days without rows), oldest first."""
        rows = self.daily.get(key, {})
        days = range(start - start % DAY, end, DAY)
        return np.array([getattr(rows[d], metric) if d in rows else 0 for d in days], dtype=float)

    def entities(self, kinds: tuple[str, ...] = ("user", "sa", "host")) -> list[EntityKey]:
        return sorted(k for k in self.hourly if k[0] in kinds)

    def fingerprint(self, key: EntityKey, start: int, end: int, utc_offset: int = 0) -> np.ndarray | None:
        """12-feature behavior fingerprint (``entity_features_30d``) over [start, end)."""
        rows = self.hourly_rows(key, start, end)
        if len(rows) < 4:
            return None
        ev = np.array([r.events for _, r in rows], dtype=float)
        by = np.array([r.bytes_out for _, r in rows], dtype=float)
        hosts, apps, countries = set(), set(), set()
        offhours = vpn = 0
        for t, r in rows:
            hosts |= r.dst_hosts
            apps |= r.apps
            countries |= r.countries
            local = ((t // HOUR) + utc_offset) % 24
            offhours += r.events if local < 7 or local >= 19 else 0
            vpn += r.vpn
        total = ev.sum()
        return np.array([
            ev.mean(), ev.std(), by.mean(), np.percentile(by, 95),
            np.mean([r.failures for _, r in rows]), len(hosts), len(apps), len(countries),
            offhours / total, vpn / total,
            np.mean([r.share_accesses for _, r in rows]), np.mean([r.uploads for _, r in rows]),
        ])
