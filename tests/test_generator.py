import ipaddress
import json

import numpy as np
import pytest

from constellation.generator import GeneratorConfig, generate
from constellation.generator.org import build_org
from constellation.geo import haversine_km
from constellation.normalizer import Normalizer
from tests.conftest import SMALL

DOC_NETS = [ipaddress.ip_network(n) for n in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24")]


def test_generation_is_seeded():
    a = generate(GeneratorConfig(seed=11, n_users=24, days=10, training_days=2, episodes_per_class=1))
    b = generate(GeneratorConfig(seed=11, n_users=24, days=10, training_days=2, episodes_per_class=1))
    c = generate(GeneratorConfig(seed=12, n_users=24, days=10, training_days=2, episodes_per_class=1))
    assert a.raw_events[:200] == b.raw_events[:200]
    assert a.raw_events[:200] != c.raw_events[:200]


def test_episode_counts_and_distinct_actors(dataset):
    by_class = {}
    for e in dataset.episodes:
        by_class.setdefault(e.scenario, []).append(e)
    assert {k: len(v) for k, v in by_class.items()} == {f"s{i}": 2 for i in range(1, 6)}
    actors = [e.entities[0] for e in dataset.episodes]
    assert len(actors) == len(set(actors))
    assert all(e.start >= SMALL.detection_start for e in dataset.episodes)


def test_only_synthetic_identifiers(dataset):
    blob = json.dumps(dataset.raw_events[:5000])
    for ev in dataset.raw_events:
        ip = ev.get("client_ip") or ev.get("public_ip") or ev.get("ip") or ev.get("callerIp")
        if ip:
            assert any(ipaddress.ip_address(ip) in n for n in DOC_NETS)
    assert "@" in blob and all(a.endswith(".example") for a in dataset.org.account_index())


def test_malicious_labels_fall_inside_their_episode(dataset):
    norm = Normalizer(dataset.org, dataset.geoip)
    episodes = {e.episode_id: e for e in dataset.episodes}
    labels = dataset.labels()
    assert len(labels) == len(dataset.raw_events)
    for raw in dataset.raw_events:
        lab = raw["_label"]
        if lab["malicious"]:
            ep = episodes[lab["episode"]]
            ts = norm.normalize(dict(raw)).ts
            assert ep.start <= ts <= ep.end


def test_s1_login_pair_is_physically_impossible(dataset):
    norm = Normalizer(dataset.org, dataset.geoip)
    for ep in (e for e in dataset.episodes if e.scenario == "s1"):
        logons = [norm.normalize(dict(r)) for r in dataset.raw_events
                  if r["_label"]["episode"] == ep.episode_id and r["source"] == "auth"]
        a, b = logons[0], logons[1]
        kmh = haversine_km(a.geo.lat, a.geo.lon, b.geo.lat, b.geo.lon) / ((b.ts - a.ts) / 3600)
        assert kmh > 900


def test_org_requires_minimum_size():
    with pytest.raises(ValueError):
        build_org(np.random.default_rng(0), 10)
    org = build_org(np.random.default_rng(0), 24, n_ci=5, n_fin=4)
    assert sum(s.purpose == "ci_cd" for s in org.sas.values()) == 5
    assert sum(h.role == "finance_app" for h in org.hosts.values()) == 4
    assert {d.ds_id for d in org.stores.values() if d.crown_jewel} >= {"payroll-db", "crm-db"}
