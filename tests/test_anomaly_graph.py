import re
from pathlib import Path

import numpy as np

from constellation.anomaly import RobustZScorer
from constellation.graph import BEHAVIORAL_LABELS, ENTITLEMENT_LABELS, BehaviorGraph

ROOT = Path(__file__).resolve().parents[1]


def test_robust_scorer_flags_spikes_only():
    s = RobustZScorer()
    hist = np.random.default_rng(0).normal(100, 10, 200)
    assert s.fit(hist[:10]) is None
    pts = s.detect(hist, [100, 115, 400])
    assert [p.is_anomaly for p in pts] == [False, False, True]
    assert pts[0].anomaly_probability < pts[1].anomaly_probability < pts[2].anomaly_probability
    assert pts[2].upper_bound < 400


def _graph():
    g = BehaviorGraph()
    g.add_node("u-1", "Users")
    g.add_node("sa-etl", "ServiceAccounts")
    for h in ("lt-1", "etl-01", "jump-01"):
        g.add_node(h, "Hosts")
    g.add_node("crm-db", "DataStores", sensitivity="crown_jewel", crown_jewel=True)
    g.add_node("wiki", "DataStores", sensitivity="internal", crown_jewel=False)
    g.upsert_edge("RUNS_AS", "etl-01", "sa-etl")
    g.upsert_edge("SA_ACCESSED", "sa-etl", "crm-db", ts=0)
    g.upsert_edge("ACCESSED", "u-1", "wiki", ts=0)
    return g


def test_blast_radius_three_hops_and_newly_used():
    g = _graph()
    assert g.blast_radius("u-1") == []
    g.upsert_edge("LOGGED_INTO", "u-1", "etl-01", ts=1000)
    [hit] = g.blast_radius("u-1", new_since=500)
    assert (hit.ds_id, hit.hops, hit.newly_used) == ("crm-db", 3, True)
    assert hit.path_str() == "u-1 -LOGGED_INTO-> etl-01 -RUNS_AS-> sa-etl -SA_ACCESSED-> crm-db"
    assert g.blast_radius("u-1", new_since=2000)[0].newly_used is False
    assert g.blast_radius("u-1", max_hops=2) == []


def test_upsert_is_blind_and_typed():
    g = _graph()
    assert g.upsert_edge("CONNECTS_TO", "jump-01", "etl-01", ts=5) is True
    assert g.upsert_edge("CONNECTS_TO", "jump-01", "etl-01", ts=9) is False
    [e] = g.edges("CONNECTS_TO")
    assert (e.first_seen, e.last_seen) == (5, 9)
    assert g.upsert_edge("CONNECTS_TO", "jump-01", "nowhere", ts=1) is False


def test_lateral_movement_shortest_path():
    g = _graph()
    g.upsert_edge("CONNECTS_TO", "jump-01", "etl-01", ts=1)
    path = g.shortest_path("jump-01", "crm-db")
    assert [e.label for e in path] == ["CONNECTS_TO", "RUNS_AS", "SA_ACCESSED"]
    assert g.shortest_path("crm-db", "jump-01") is None


def test_ddl_edge_labels_match_graph_model():
    ddl = (ROOT / "sql/spanner/ddl.sql").read_text()
    labels = set(re.findall(r"\bLABEL ([A-Z_]+)\b", ddl)) - {"PROPERTIES"}
    assert labels == (ENTITLEMENT_LABELS | BEHAVIORAL_LABELS)
    assert "CREATE PROPERTY GRAPH BehaviorGraph" in ddl and "version_retention_period = '7d'" in ddl


def test_query_files_present():
    queries = {p.name: p.read_text() for p in (ROOT / "sql/spanner/queries").glob("*.gql")}
    assert {"blast_radius.gql", "blast_radius_path.gql", "lateral_movement.gql"} <= set(queries)
    assert all("GRAPH BehaviorGraph" in q and "ANY SHORTEST" in q for q in queries.values())
    cmv = (ROOT / "sql/bigtable/cmv_entity_hourly.sql").read_text()
    assert "HLL_COUNT.INIT" in cmv and "TIMESTAMP_TRUNC(_timestamp, HOUR)" in cmv
    bq = (ROOT / "sql/bigquery").glob("*.sql")
    text = " ".join(p.read_text() for p in bq)
    assert "model_type='KMEANS'" in text and "AI.DETECT_ANOMALIES" in text
