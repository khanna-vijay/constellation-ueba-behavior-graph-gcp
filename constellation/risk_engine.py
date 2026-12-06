"""Explainable risk engine (C8, §10.4).

Every point is a :class:`Contribution` with a signal name, the evidence behind it
and a human-readable reason. Contributions are fused per entity as

    points(s, e) = base(s) x severity(s) x asset(e) x hr(e) x novelty(s, e)
    risk(e, t)   = sum over signal types of the strongest decayed contribution in 24 h

and a case opens when risk reaches the threshold.
"""

from __future__ import annotations

import bisect
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import yaml

from constellation.anomaly import Baseline, RobustZScorer
from constellation.features import DAY, HOUR, EntityKey, FeatureStore
from constellation.generator.org import Org
from constellation.geo import TRUSTED_ASNS, VPN_EGRESS_ASNS, haversine_km
from constellation.graph import BehaviorGraph
from constellation.peers import PeerModel
from constellation.schema import NormalizedEvent

DEFAULT_WEIGHTS = Path(__file__).resolve().parents[1] / "config" / "risk_weights.yaml"
ANOMALY_METRICS = ("bytes_out", "events", "distinct_hosts")
ANOMALY_FLOORS = {"bytes_out": 2e6, "events": 5.0, "distinct_hosts": 2.0}


def load_weights(path: str | Path | None = None) -> dict:
    with open(path or DEFAULT_WEIGHTS) as f:
        return yaml.safe_load(f)


@dataclass(frozen=True, slots=True)
class Contribution:
    ts: int
    entity: EntityKey
    signal: str
    points: float
    raw_points: float      # before the novelty factor
    key: str               # what makes two contributions "the same" (an ASN, a feature, ...)
    reason: str
    evidence: dict = field(default_factory=dict, hash=False, compare=False)


@dataclass
class Case:
    case_id: int
    entity: EntityKey
    opened_at: int
    risk_score: float
    contributions: list[Contribution]
    status: str = "open"

    @property
    def signals(self) -> list[str]:
        return sorted({c.signal for c in self.contributions})

    @property
    def scenario_guess(self) -> str:
        s = set(self.signals)
        if "first_interactive_sa_logon" in s:
            return "service_account_abuse"
        if "impossible_travel" in s or {"new_country", "new_asn"} & s:
            return "credential_compromise"
        if "dlp_match" in s:
            return "insider_exfiltration"
        if "upload_trend_21d" in s:
            return "low_and_slow_exfiltration"
        return "behavioral_anomaly"


@dataclass(slots=True)
class LoginPoint:
    ts: int
    loc_id: str
    city: str
    country: str
    lat: float
    lon: float
    asn: int | None


@dataclass
class EntityState:
    contributions: list[Contribution] = field(default_factory=list)
    last_login: LoginPoint | None = None
    n_logins: int = 0
    asns: set[int] = field(default_factory=set)
    countries: set[str] = field(default_factory=set)
    sa_interactive: bool = False
    edge_version: int = 0
    blast_cache: tuple[int, int] | None = None   # (computed_at, edge_version)


class RiskEngine:
    def __init__(self, org: Org, features: FeatureStore, graph: BehaviorGraph,
                 weights: dict | None = None, peers: PeerModel | None = None,
                 scorer: RobustZScorer | None = None, peer_enabled: bool = True,
                 latency_s: int = 20, history_start: int = 0) -> None:
        self.org, self.features, self.graph, self.peers = org, features, graph, peers
        self.w = weights or load_weights()
        self.sig = self.w["signals"]
        self.scorer = scorer or RobustZScorer()
        self.peer_enabled = peer_enabled
        self.latency_s = latency_s
        self.history_start = history_start
        self.state: dict[EntityKey, EntityState] = defaultdict(EntityState)
        self.cases: list[Case] = []
        self.open_cases: dict[EntityKey, Case] = {}
        self.baselines: dict[tuple[EntityKey, str], Baseline] = {}
        self._active: set[EntityKey] = set()
        self._hr = defaultdict(list)
        for ts, uid, status in sorted(org.hr_changes):
            self._hr[uid].append((ts, status))

    # -- multipliers -----------------------------------------------------------------------
    def hr_status(self, user_id: str, ts: int) -> str:
        changes = self._hr.get(user_id, [])
        i = bisect.bisect_right([t for t, _ in changes], ts)
        return changes[i - 1][1] if i else "active"

    def asset_multiplier(self, entity: EntityKey) -> float:
        m = self.w["multipliers"]
        etype, eid = entity
        if etype == "host":
            host = self.org.hosts.get(eid)
            return m["asset_tier"][host.tier] if host else 1.0
        if etype == "sa":
            return m["service_account"]
        user = self.org.users.get(eid)
        return m["user_privileged"] if user and user.privileged else m["user_default"]

    def hr_multiplier(self, entity: EntityKey, ts: int) -> float:
        if entity[0] == "user" and self.hr_status(entity[1], ts) == "resignation_submitted":
            return self.w["multipliers"]["hr_resignation"]
        return 1.0

    # -- fusion ----------------------------------------------------------------------------
    def risk(self, entity: EntityKey, now: int) -> float:
        hl = self.w["half_life_hours"] * HOUR
        window = self.w["window_hours"] * HOUR
        best: dict[str, float] = {}
        for c in self.state[entity].contributions:
            age = now - c.ts
            if 0 <= age <= window:
                best[c.signal] = max(best.get(c.signal, 0.0), c.points * 0.5 ** (age / hl))
        return sum(best.values())

    def _add(self, entity: EntityKey, ts: int, signal: str, base: float, key: str, reason: str,
             severity: float = 1.0, evidence: dict | None = None,
             dedupe_s: int = HOUR) -> Contribution | None:
        st = self.state[entity]
        raw = base * severity * self.asset_multiplier(entity) * self.hr_multiplier(entity, ts)
        novelty_s = self.w["novelty_window_days"] * DAY
        prior = [c for c in st.contributions
                 if c.signal == signal and c.key == key and ts - c.ts <= novelty_s]
        if any(ts - c.ts < dedupe_s and c.raw_points >= raw for c in prior):
            return None   # already counted recently
        repeat = any(c.raw_points >= raw * 0.999 for c in prior)
        pts = round(raw * (self.w["novelty_repeat_factor"] if repeat else 1.0), 1)
        c = Contribution(ts, entity, signal, pts, raw, key, f"+{pts:g} {reason}", evidence or {})
        st.contributions.append(c)
        st.contributions = [x for x in st.contributions if ts - x.ts <= novelty_s]
        if entity in self.open_cases:
            self.open_cases[entity].contributions.append(c)
        return c

    def _maybe_open(self, entity: EntityKey, ts: int) -> None:
        score = self.risk(entity, ts)
        if entity in self.open_cases:
            case = self.open_cases[entity]
            case.risk_score = max(case.risk_score, round(score, 1))
            return
        if score >= self.w["case_threshold"]:
            window = self.w["window_hours"] * HOUR
            evidence = [c for c in self.state[entity].contributions if ts - c.ts <= window]
            case = Case(1000 + len(self.cases), entity, ts + self.latency_s, round(score, 1), evidence)
            self.cases.append(case)
            self.open_cases[entity] = case

    # -- online path -----------------------------------------------------------------------
    def observe(self, ev: NormalizedEvent, new_edges: list | None = None, score: bool = True) -> None:
        """Process one normalized event. With ``score=False`` only history is updated."""
        entity = ev.primary_entity
        st = self.state[entity]
        if new_edges:
            st.edge_version += 1
        self._active.add(entity)
        if ev.src_host:
            self._active.add(("host", ev.src_host))
        if ev.is_interactive_logon and ev.geo:
            self._logon(entity, st, ev, score)
        if not score:
            return
        if ev.activity == "dlp_match" and ev.severity >= self.sig["dlp_match"]["min_severity"]:
            self._add(entity, ev.ts, "dlp_match", self.sig["dlp_match"]["base"], ev.resource or "",
                      f"DLP match severity {ev.severity} on {ev.app}: `{ev.resource}`",
                      severity=ev.severity / 3, evidence={"event_id": ev.event_id})
        if self.peer_enabled and self.peers and entity[0] in ("user", "sa"):
            self._peer(entity, ev.ts)
        self._blast(entity, st, ev.ts)
        self._maybe_open(entity, ev.ts)

    def _logon(self, entity: EntityKey, st: EntityState, ev: NormalizedEvent, score: bool) -> None:
        g = ev.geo
        here = LoginPoint(ev.ts, g.loc_id, g.city, g.country, g.lat, g.lon, ev.asn)
        prev = st.last_login
        trusted = ev.asn in TRUSTED_ASNS
        if score and prev and prev.loc_id != here.loc_id:
            cfg = self.sig["impossible_travel"]
            km = haversine_km(prev.lat, prev.lon, here.lat, here.lon)
            dt = max(here.ts - prev.ts, 60)
            kmh = km / (dt / HOUR)
            if km >= cfg["min_km"] and kmh > cfg["max_kmh"]:
                damp = ev.asn in VPN_EGRESS_ASNS or prev.asn in VPN_EGRESS_ASNS
                self._add(entity, ev.ts, "impossible_travel", cfg["dampened" if damp else "base"],
                          f"{prev.loc_id}->{here.loc_id}",
                          f"impossible travel: {prev.city} -> {here.city}, {km:,.0f} km in "
                          f"{dt / 60:.0f} min ({kmh:,.0f} km/h > {cfg['max_kmh']})"
                          + (" [dampened: corporate/VPN egress]" if damp else ""),
                          evidence={"km": round(km), "kmh": round(kmh), "asn": ev.asn})
        if score and not trusted and st.n_logins >= self.w["min_logins_for_novelty"]:
            if g.country not in st.countries:
                self._add(entity, ev.ts, "new_country", self.sig["new_country"]["base"], g.country,
                          f"new country {g.country} (ASN {ev.asn}) never seen for {entity[1]}")
            elif ev.asn not in st.asns:
                self._add(entity, ev.ts, "new_asn", self.sig["new_asn"]["base"], str(ev.asn),
                          f"new ASN {ev.asn} ({g.city}) never seen for {entity[1]}")
        if entity[0] == "sa" and ev.logon_type == "interactive" and not st.sa_interactive:
            st.sa_interactive = True
            if score:
                self._add(entity, ev.ts, "first_interactive_sa_logon",
                          self.sig["first_interactive_sa_logon"]["base"], ev.dst_host or "",
                          f"first interactive logon by service account {entity[1]} on {ev.dst_host}")
        st.last_login = here
        st.n_logins += 1
        if ev.asn is not None:
            st.asns.add(ev.asn)
        st.countries.add(g.country)

    def _peer(self, entity: EntityKey, ts: int) -> None:
        row = self.features.current_hour(entity, ts)
        devs = self.peers.deviations(entity, row.peer_vector(), ts, self.sig["peer_deviation"]["z"],
                                     self.w.get("peer_min_delta"))
        if devs:
            d = devs[0]
            fmt = (lambda v: f"{v / 1e6:.1f} MB") if d.feature == "bytes_out" else (lambda v: f"{v:.1f}")
            self._add(entity, ts, "peer_deviation", self.sig["peer_deviation"]["base"], d.feature,
                      f"peer deviation: {d.feature} {fmt(d.value)} is {d.z:.1f}σ above cluster {d.cluster} "
                      f"(hour {d.hour:02d}, μ={fmt(d.mu)})",
                      evidence={"feature": d.feature, "z": round(d.z, 2), "cluster": d.cluster})

    def _blast(self, entity: EntityKey, st: EntityState, ts: int) -> None:
        if entity[0] not in ("user", "sa"):
            return
        if self.risk(entity, ts) < self.w["case_threshold"] / 2:
            return
        ttl = self.w["blast_radius_cache_minutes"] * 60
        if st.blast_cache and ts - st.blast_cache[0] < ttl and st.blast_cache[1] == st.edge_version:
            return
        st.blast_cache = (ts, st.edge_version)
        cfg = self.sig["crown_jewel_path"]
        hits = [h for h in self.graph.blast_radius(entity[1], cfg["max_hops"], ts - DAY) if h.newly_used]
        if hits:
            names = ",".join(sorted(h.ds_id for h in hits))
            self._add(entity, ts, "crown_jewel_path", cfg["base"], names,
                      f"newly used path to {len(hits)} crown jewel(s) within {cfg['max_hops']} hops: "
                      f"{hits[0].path_str()}",
                      evidence={"stores": names, "hops": [h.hops for h in hits]}, dedupe_s=DAY)

    # -- warm path (hourly / daily) -------------------------------------------------------------
    def hourly_tick(self, hour_ts: int) -> None:
        """Score the hour that just closed, as the scheduled ``AI.DETECT_ANOMALIES`` run would."""
        cfg = self.sig["timesfm_anomaly"]
        active, self._active = self._active, set()
        for entity in active:
            row = self.features.hourly.get(entity, {}).get(hour_ts - HOUR)
            if row is None:
                continue
            best = None
            for metric in ANOMALY_METRICS:
                base = self.baselines.get((entity, metric))
                if base is None:
                    continue
                value = float(getattr(row, metric))
                pt = self.scorer.score(base, value)
                if pt.is_anomaly and (best is None or pt.anomaly_probability > best[1].anomaly_probability):
                    best = (metric, pt)
            if best:
                metric, pt = best
                thr = cfg["prob_threshold"]
                frac = min(1.0, (pt.anomaly_probability - thr) / (1 - thr))
                base_pts = cfg["base_min"] + (cfg["base_max"] - cfg["base_min"]) * frac
                self._add(entity, hour_ts, "timesfm_anomaly", base_pts, metric,
                          f"time-series anomaly: {metric}={pt.value:,.0f} above upper bound "
                          f"{pt.upper_bound:,.0f} (p={pt.anomaly_probability:.3f})",
                          evidence={"metric": metric, "p": round(pt.anomaly_probability, 4)})
                self._maybe_open(entity, hour_ts)

    def refresh_baselines(self, day_ts: int, lookback_days: int = 21) -> None:
        start = max(self.history_start, day_ts - lookback_days * DAY)
        for entity, rows in self.features.hourly.items():
            hist = [r for t, r in rows.items() if start <= t < day_ts]
            for metric in ANOMALY_METRICS:
                values = np.array([getattr(r, metric) for r in hist], dtype=float)
                base = self.scorer.fit(values, floor=ANOMALY_FLOORS[metric])
                if base is not None:
                    self.baselines[(entity, metric)] = base

    def daily_tick(self, day_ts: int) -> None:
        """Daily jobs: refresh anomaly baselines and evaluate the 21-day trend rule."""
        self.refresh_baselines(day_ts)
        cfg = self.sig["upload_trend_21d"]
        start = max(self.history_start, day_ts - 21 * DAY)
        for entity in self.features.entities(("host",)):
            series = self.features.daily_series(entity, "dns_bytes", start, day_ts)
            if len(series) < cfg["min_days"] + 7:
                continue
            ref = series[: len(series) - 7]
            med = float(np.median(ref))
            mad = float(np.median(np.abs(ref - med))) * 1.4826
            threshold = med + max(4 * mad, cfg["floor_bytes"])
            streak = 0
            for v in series[::-1]:
                if v <= threshold:
                    break
                streak += 1
            if streak >= cfg["min_days"]:
                excess = float(np.sum(series[-streak:] - med))
                sev = min(2.0, max(1.0, excess / cfg["reference_bytes"]))
                self._add(entity, day_ts, "upload_trend_21d", cfg["base"], "dns_bytes",
                          f"21-day upload trend: DNS egress above baseline for {streak} consecutive "
                          f"days ({excess / 1e6:.1f} MB over a {med / 1e3:.0f} KB/day median)",
                          severity=sev, evidence={"streak_days": streak, "excess_bytes": round(excess)})
                self._maybe_open(entity, day_ts)

