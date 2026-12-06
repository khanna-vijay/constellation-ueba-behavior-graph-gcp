"""Replay a dataset through the hot and warm paths in synthetic time.

Order per event: normalize -> feature store (CMV) -> edge writer (Spanner) -> risk
engine. Hour and day boundaries trigger the scheduled jobs. Peer groups and
baselines are fitted once at the end of the training period, then frozen.
"""

from __future__ import annotations

from dataclasses import dataclass

from constellation.features import DAY, HOUR, FeatureStore
from constellation.generator.main import Dataset
from constellation.geo import CITIES
from constellation.graph import BehaviorGraph, graph_from_org
from constellation.normalizer import EdgeWriter, Normalizer
from constellation.peers import PeerModel, fit_peers
from constellation.risk_engine import Case, RiskEngine, load_weights


@dataclass
class PipelineResult:
    cases: list[Case]
    engine: RiskEngine
    features: FeatureStore
    graph: BehaviorGraph
    peers: PeerModel | None
    events: int
    edge_upserts: int


def run_pipeline(ds: Dataset, weights: dict | None = None, peer_enabled: bool = True,
                 latency_s: int = 20) -> PipelineResult:
    cfg = ds.config
    weights = weights or load_weights()
    norm = Normalizer(ds.org, ds.geoip)
    features = FeatureStore()
    graph = graph_from_org(ds.org)

    def sink(label, src, dst, ts, extra):
        return graph.upsert_edge(label, src, dst, ts, extra)

    edges = EdgeWriter(sink)
    engine = RiskEngine(ds.org, features, graph, weights, peer_enabled=peer_enabled,
                        latency_s=latency_s, history_start=cfg.start_ts)
    offsets = {("user", u.user_id): CITIES[u.home_loc].utc_offset for u in ds.org.users.values()}
    next_hour = cfg.start_ts + HOUR
    scoring = False
    n = 0
    for raw in ds.raw_events:
        ev = norm.normalize(raw)
        if ev is None:
            continue
        while ev.ts >= next_hour:
            if next_hour >= cfg.detection_start and not scoring:
                engine.peers = fit_peers(features, features.entities(("user", "sa")),
                                         cfg.start_ts, cfg.detection_start, offsets, seed=cfg.seed)
                scoring = True
            if next_hour % DAY == cfg.start_ts % DAY:
                (engine.daily_tick if scoring else engine.refresh_baselines)(next_hour)
            if scoring:
                engine.hourly_tick(next_hour)
            next_hour += HOUR
        features.add(ev)
        new_edges = edges.write(ev)
        engine.observe(ev, new_edges, score=scoring)
        n += 1
    return PipelineResult(engine.cases, engine, features, graph, engine.peers, n, edges.upserts)
