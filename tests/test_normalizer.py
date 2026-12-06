import json

import pytest

from constellation.normalizer import EdgeWriter, Normalizer, SchemaError, edges_for
from constellation.schema import NormalizedEvent


def _norm(dataset):
    return Normalizer(dataset.org, dataset.geoip)


def test_every_source_maps_to_the_common_schema(dataset):
    norm = _norm(dataset)
    seen = {}
    for raw in dataset.raw_events:
        seen.setdefault(raw["source"], raw)
    assert set(seen) == {"auth", "vpn", "edr", "cloud_audit", "saas", "dlp"}
    for src, raw in seen.items():
        ev = norm.normalize(dict(raw))
        assert ev.source_type == src and isinstance(ev.ts, int) and ev.activity
        assert ev.primary_entity[0] in ("user", "sa", "host")


def test_auth_enrichment_adds_geo_and_asn(dataset):
    norm = _norm(dataset)
    raw = next(r for r in dataset.raw_events if r["source"] == "auth" and r["result"] == "SUCCESS"
               and "@cymbal.example" in r["user"])
    ev = norm.normalize(dict(raw))
    assert ev.entity_type == "user" and ev.user_id.startswith("u-")
    assert ev.geo is not None and ev.asn is not None and ev.outcome == "success"


def test_labels_never_reach_normalized_events(dataset):
    """Guards against ground-truth leakage into the hot store (§11.1)."""
    norm = _norm(dataset)
    malicious = [r for r in dataset.raw_events if r["_label"]["malicious"]][:300]
    assert malicious
    for raw in malicious:
        d = norm.normalize(dict(raw)).to_dict()
        blob = json.dumps(d)
        assert "_label" not in d and '"malicious"' not in blob and '"episode"' not in blob


def test_idempotent_by_event_id(dataset):
    norm = _norm(dataset)
    raw = dataset.raw_events[0]
    assert norm.normalize(dict(raw)) is not None
    assert norm.normalize(dict(raw)) is None


def test_schema_validation(dataset):
    norm = _norm(dataset)
    with pytest.raises(SchemaError):
        norm.normalize({"source": "auth", "event_id": "x", "time": "2026-11-02T00:00:00.000000Z"})
    with pytest.raises(SchemaError):
        norm.normalize({"source": "netflow"})


def test_edges_for_user_and_service_account():
    ev = NormalizedEvent("1", 0, "edr", "share_access", "success", user_id="u-00001",
                         entity_type="user", dst_host="fs-it", extra={"ds_id": "it-shared"})
    assert edges_for(ev) == [("LOGGED_INTO", "u-00001", "fs-it"), ("ACCESSED", "u-00001", "it-shared")]
    sa = NormalizedEvent("2", 0, "auth", "logon", "success", user_id="sa-ci-01", entity_type="sa",
                         dst_host="jump-01", logon_type="interactive")
    assert edges_for(sa) == [("SA_LOGGED_INTO", "sa-ci-01", "jump-01")]
    net = NormalizedEvent("3", 0, "edr", "network_connect", "success", src_host="etl-01", dst_host="db-01")
    assert edges_for(net) == [("CONNECTS_TO", "etl-01", "db-01")]


def test_edge_writer_upserts_once_per_five_minute_bucket():
    calls = []
    writer = EdgeWriter(lambda *a: calls.append(a) or len(calls) == 1)
    mk = lambda ts: NormalizedEvent(str(ts), ts, "edr", "network_connect", "success",  # noqa: E731
                                    src_host="a", dst_host="b")
    assert writer.write(mk(0)) == [("CONNECTS_TO", "a", "b")]
    writer.write(mk(100))
    writer.write(mk(299))
    assert len(calls) == 1
    assert writer.write(mk(300)) == []     # next bucket: upserted again, but no longer new
    assert len(calls) == 2
