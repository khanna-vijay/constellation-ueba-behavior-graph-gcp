import ipaddress

import pytest

from constellation.geo import CITIES, GeoIpTable, distance_km, haversine_km
from constellation.schema import SHARD_COUNT, bigtable_row_key, parse_row_key, shard_for

DOC_NETS = [ipaddress.ip_network(n) for n in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24")]


def test_haversine_tokyo_sao_paulo_matches_design():
    assert distance_km("jp-tyo", "br-sao") == pytest.approx(18_500, rel=0.02)
    assert haversine_km(0, 0, 0, 0) == 0


def test_row_key_format_and_roundtrip():
    key = bigtable_row_key("user", "u-01234", 1_700_000_000, shard=3)
    prefix, eid, shard, inv = key.split("#")
    assert (prefix, eid, shard, len(inv)) == ("u", "u-01234", "03", 19)
    assert parse_row_key(key) == ("u", "u-01234", 3, 1_700_000_000)


def test_row_keys_sort_newest_first():
    older = bigtable_row_key("host", "fs-it", 1_000)
    newer = bigtable_row_key("host", "fs-it", 2_000)
    assert sorted([older, newer]) == [newer, older]


def test_sharding_only_for_hot_entities():
    assert shard_for("abc", events_per_second=5) == 0
    assert all(0 <= shard_for(f"e{i}", 500) < SHARD_COUNT for i in range(50))
    assert len({shard_for(f"e{i}", 500) for i in range(200)}) > 8
    with pytest.raises(ValueError):
        bigtable_row_key("user", "u-1", 0, shard=16)


def test_geoip_uses_documentation_ranges_and_is_stable():
    t = GeoIpTable()
    ip = t.ip_for(64500, "jp-tyo")
    assert t.ip_for(64500, "jp-tyo") == ip
    assert any(ipaddress.ip_address(ip) in n for n in DOC_NETS)
    hit = t.lookup(ip)
    assert hit.asn == 64500 and hit.loc == CITIES["jp-tyo"]
    assert t.lookup("10.0.0.1") is None
