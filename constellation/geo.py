"""Synthetic geo-IP table and distance helpers.

All IPs come from the RFC 5737 documentation ranges and all ASNs from the
RFC 5398 documentation ranges, so nothing here identifies a real network.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Location:
    loc_id: str
    country: str
    city: str
    lat: float
    lon: float
    utc_offset: int


CITIES: dict[str, Location] = {
    c.loc_id: c
    for c in (
        Location("us-nyc", "US", "New York", 40.71, -74.01, -5),
        Location("us-chi", "US", "Chicago", 41.88, -87.63, -6),
        Location("de-fra", "DE", "Frankfurt", 50.11, 8.68, 1),
        Location("de-ber", "DE", "Berlin", 52.52, 13.40, 1),
        Location("jp-tyo", "JP", "Tokyo", 35.68, 139.69, 9),
        Location("jp-osa", "JP", "Osaka", 34.69, 135.50, 9),
        Location("sa-ruh", "SA", "Riyadh", 24.71, 46.68, 3),
        Location("sa-jed", "SA", "Jeddah", 21.49, 39.19, 3),
        # Locations that only appear in scenarios.
        Location("br-sao", "BR", "Sao Paulo", -23.55, -46.63, -3),
        Location("ng-los", "NG", "Lagos", 6.52, 3.38, 1),
        Location("ro-buh", "RO", "Bucharest", 44.43, 26.10, 2),
        Location("sg-sin", "SG", "Singapore", 1.35, 103.82, 8),
        Location("gb-lon", "GB", "London", 51.51, -0.13, 0),
    )
}

REGION_CITIES: dict[str, tuple[str, ...]] = {
    "US": ("us-nyc", "us-chi"),
    "DE": ("de-fra", "de-ber"),
    "JP": ("jp-tyo", "jp-osa"),
    "SA": ("sa-ruh", "sa-jed"),
}
ATTACK_CITIES = ("br-sao", "ng-los", "ro-buh")
TRAVEL_CITIES = ("gb-lon", "sg-sin", "de-fra", "us-nyc", "jp-tyo")

# RFC 5398 documentation ASNs.
ASN_CORPORATE = 64500       # office egress
ASN_CORP_VPN = 64501        # corporate VPN concentrators (egress in every region)
ASN_COMMERCIAL_VPN = 64502  # sanctioned commercial VPN provider
TRUSTED_ASNS = frozenset({ASN_CORPORATE, ASN_CORP_VPN, ASN_COMMERCIAL_VPN})
# Egress that legitimately geolocates far from the user: dampens impossible travel.
VPN_EGRESS_ASNS = frozenset({ASN_CORP_VPN, ASN_COMMERCIAL_VPN})


def residential_asn(loc_id: str, variant: int = 0) -> int:
    """Stable residential/hotel ISP ASN per city (65536-65551 and 64503-64511)."""
    pool = list(range(64503, 64512)) + list(range(65536, 65552))
    idx = (sorted(CITIES).index(loc_id) * 2 + variant) % len(pool)
    return pool[idx]


@dataclass(frozen=True, slots=True)
class GeoIp:
    ip: str
    asn: int
    loc: Location


class GeoIpTable:
    """Deterministic (asn, city) -> documentation-range IP mapping, and the reverse lookup."""

    _BLOCKS = ("192.0.2", "198.51.100", "203.0.113")

    def __init__(self) -> None:
        self._by_ip: dict[str, GeoIp] = {}
        self._by_key: dict[tuple[int, str], str] = {}
        self._next = 0

    def ip_for(self, asn: int, loc_id: str) -> str:
        key = (asn, loc_id)
        if key not in self._by_key:
            block, host = divmod(self._next, 254)
            if block >= len(self._BLOCKS):
                raise RuntimeError("documentation IP space exhausted")
            ip = f"{self._BLOCKS[block]}.{host + 1}"
            self._next += 1
            self._by_key[key] = ip
            self._by_ip[ip] = GeoIp(ip, asn, CITIES[loc_id])
        return self._by_key[key]

    def lookup(self, ip: str | None) -> GeoIp | None:
        return self._by_ip.get(ip) if ip else None


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def distance_km(a: str, b: str) -> float:
    la, lb = CITIES[a], CITIES[b]
    return haversine_km(la.lat, la.lon, lb.lat, lb.lon)
