"""Normalizer (C3): validate, map to the common schema, enrich, strip labels, emit edges.

The edge writer upserts each (label, source, destination) pair at most once per
5-minute bucket, mirroring the blind ``INSERT OR UPDATE`` pattern used against
Spanner (§8.3).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime

from constellation.generator.org import Org
from constellation.geo import GeoIpTable
from constellation.schema import Geo, NormalizedEvent

REQUIRED = {
    "auth": ("event_id", "time", "user", "result"),
    "vpn": ("id", "timestamp", "username", "public_ip"),
    "edr": ("uuid", "ts_ms", "device", "action"),
    "cloud_audit": ("insertId", "timestamp", "principalEmail", "methodName"),
    "saas": ("event_id", "time", "actor", "app", "op"),
    "dlp": ("incident_id", "detected_at", "user", "severity"),
}
EDGE_BUCKET_S = 300
HIGH_SIGNAL_SEVERITY = 3


class SchemaError(ValueError):
    pass


def _parse_iso(s: str) -> int:
    return int(datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=UTC).timestamp())


@dataclass
class Normalizer:
    org: Org
    geoip: GeoIpTable
    _seen: set[str] = field(default_factory=set)

    def __post_init__(self) -> None:
        self._accounts = self.org.account_index()
        self._resources = self.org.resource_index()

    def normalize(self, raw: dict) -> NormalizedEvent | None:
        """Map one raw event. Returns ``None`` for duplicates (idempotent by event id)."""
        src = raw.get("source")
        if src not in REQUIRED:
            raise SchemaError(f"unknown source {src!r}")
        missing = [k for k in REQUIRED[src] if raw.get(k) in (None, "")]
        if missing:
            raise SchemaError(f"{src}: missing {missing}")
        ev = getattr(self, f"_map_{src}")(raw)
        if ev.event_id in self._seen:
            return None
        self._seen.add(ev.event_id)
        self._enrich(ev)
        return ev   # ``_label`` is never copied: NormalizedEvent has no field for it.

    # -- per-source mappings -------------------------------------------------------------
    def _identity(self, ev: NormalizedEvent, account: str | None) -> None:
        if not account:
            return
        ev.account = account
        etype, eid = self._accounts.get(account, ("user", account))
        ev.entity_type, ev.user_id = etype, eid

    def _map_auth(self, r: dict) -> NormalizedEvent:
        ev = NormalizedEvent(r["event_id"], _parse_iso(r["time"]), "auth", "logon",
                             "success" if r["result"] == "SUCCESS" else "failure",
                             dst_host=r.get("host"), src_ip=r.get("client_ip"),
                             logon_type=r.get("logon_type"))
        self._identity(ev, r["user"])
        return ev

    def _map_vpn(self, r: dict) -> NormalizedEvent:
        ev = NormalizedEvent(r["id"], int(r["timestamp"]), "vpn", "vpn_connect",
                             "success" if r.get("status") == "ok" else "failure",
                             src_ip=r["public_ip"], logon_type="interactive")
        self._identity(ev, r["username"])
        return ev

    def _map_edr(self, r: dict) -> NormalizedEvent:
        ev = NormalizedEvent(r["uuid"], r["ts_ms"] // 1000, "edr", r["action"], "success",
                             src_host=r["device"], dst_host=r.get("remote_host"),
                             resource=r.get("object"), process=r.get("process"),
                             bytes_out=int(r.get("bytes_sent") or 0))
        self._identity(ev, r.get("user"))
        return ev

    def _map_cloud_audit(self, r: dict) -> NormalizedEvent:
        method = r["methodName"]
        activity = "data_read" if method.endswith(".read") else method
        ev = NormalizedEvent(r["insertId"], _parse_iso(r["timestamp"]), "cloud_audit", activity,
                             "success" if r.get("status", {}).get("code", 0) == 0 else "failure",
                             src_ip=r.get("callerIp"), resource=r.get("resourceName"))
        self._identity(ev, r["principalEmail"])
        return ev

    def _map_saas(self, r: dict) -> NormalizedEvent:
        ev = NormalizedEvent(r["event_id"], _parse_iso(r["time"]), "saas", r["op"], "success",
                             app=r["app"], resource=r.get("object"), src_ip=r.get("ip"),
                             bytes_out=int(r["bytes"]) if r["op"] == "upload" else 0,
                             bytes_in=int(r["bytes"]) if r["op"] != "upload" else 0)
        self._identity(ev, r["actor"])
        return ev

    def _map_dlp(self, r: dict) -> NormalizedEvent:
        ev = NormalizedEvent(r["incident_id"], _parse_iso(r["detected_at"]), "dlp", "dlp_match",
                             "success", app=r.get("app"), resource=r.get("file"),
                             severity=int(r["severity"]))
        self._identity(ev, r["user"])
        return ev

    # -- enrichment ----------------------------------------------------------------------
    def _enrich(self, ev: NormalizedEvent) -> None:
        hit = self.geoip.lookup(ev.src_ip)
        if hit:
            ev.asn = hit.asn
            loc = hit.loc
            ev.geo = Geo(loc.country, loc.city, loc.lat, loc.lon, loc.loc_id)
        if ev.entity_type == "user" and not ev.src_host and ev.source_type in ("saas", "dlp", "vpn"):
            user = self.org.users.get(ev.user_id)
            ev.src_host = user.laptop if user else None
        if ev.resource in self._resources:
            ev.extra["ds_id"] = self._resources[ev.resource]

    def is_high_signal(self, ev: NormalizedEvent) -> bool:
        return ev.activity == "dlp_match" and ev.severity >= HIGH_SIGNAL_SEVERITY


def edges_for(ev: NormalizedEvent) -> list[tuple[str, str, str]]:
    """Behavioral edges implied by an event, as (label, source, destination)."""
    out: list[tuple[str, str, str]] = []
    etype, eid = ev.entity_type, ev.user_id
    ds_id = ev.extra.get("ds_id")
    if ev.activity == "logon" and ev.outcome == "success" and eid and ev.dst_host:
        out.append(("SA_LOGGED_INTO" if etype == "sa" else "LOGGED_INTO", eid, ev.dst_host))
    elif ev.activity == "share_access" and eid:
        if ev.dst_host:
            out.append(("SA_LOGGED_INTO" if etype == "sa" else "LOGGED_INTO", eid, ev.dst_host))
        if ds_id:
            out.append(("SA_ACCESSED" if etype == "sa" else "ACCESSED", eid, ds_id))
    elif ev.activity == "data_read" and eid and ds_id:
        out.append(("SA_ACCESSED" if etype == "sa" else "ACCESSED", eid, ds_id))
    elif ev.activity == "network_connect" and ev.src_host and ev.dst_host:
        out.append(("CONNECTS_TO", ev.src_host, ev.dst_host))
    if ev.source_type == "saas" and eid and etype == "user" and ev.app:
        out.append(("USED_APP", eid, ev.app))
    return out


class EdgeWriter:
    """Dedupes edges to one upsert per (label, src, dst) per 5-minute bucket."""

    def __init__(self, sink) -> None:
        self.sink = sink              # callable(label, src, dst, ts, extra) -> bool (new edge)
        self._last_bucket: dict[tuple[str, str, str], int] = {}
        self.upserts = 0

    def write(self, ev: NormalizedEvent) -> list[tuple[str, str, str]]:
        """Upsert the event's edges; returns the edges that are new to the graph."""
        new = []
        bucket = ev.ts // EDGE_BUCKET_S
        for edge in edges_for(ev):
            if self._last_bucket.get(edge) == bucket:
                continue
            self._last_bucket[edge] = bucket
            self.upserts += 1
            extra = {"interactive": ev.logon_type == "interactive"} if edge[0] == "SA_LOGGED_INTO" else {}
            if self.sink(*edge, ev.ts, extra):
                new.append(edge)
        return new
