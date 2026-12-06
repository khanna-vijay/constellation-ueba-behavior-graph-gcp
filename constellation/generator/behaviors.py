"""Normal behavior and the raw, per-source event shapes the normalizer must map.

Each source uses its own field names and time format on purpose, so the
normalizer has real mapping work to do (§8.3).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import numpy as np

from constellation.generator.org import DEPT_PROFILE, SANCTIONED_APPS, Org, User
from constellation.geo import ASN_CORPORATE, CITIES, GeoIpTable

NORMAL = {"scenario": None, "episode": None, "malicious": False, "step": None}


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class Emitter:
    """Appends raw events in source-native shapes. Every event carries ``_label``."""

    def __init__(self, rng: np.random.Generator, geoip: GeoIpTable) -> None:
        self.rng = rng
        self.geoip = geoip
        self.events: list[dict] = []

    def _id(self) -> str:
        hi, lo = (int(x) for x in self.rng.integers(0, 2**63, size=2))
        return str(uuid.UUID(int=(hi << 64 | lo) & (2**128 - 1), version=4))

    def _emit(self, ev: dict, label: dict | None) -> dict:
        ev["_label"] = dict(label or NORMAL)
        self.events.append(ev)
        return ev

    def auth(self, ts, account, host, ip, logon_type="interactive", ok=True, label=None):
        return self._emit({"source": "auth", "event_id": self._id(), "time": _iso(ts),
                           "user": account, "host": host, "client_ip": ip,
                           "logon_type": logon_type, "result": "SUCCESS" if ok else "FAILURE"}, label)

    def vpn(self, ts, account, ip, label=None):
        return self._emit({"source": "vpn", "id": self._id(), "timestamp": int(ts),
                           "username": account, "public_ip": ip, "action": "connect",
                           "status": "ok"}, label)

    def edr(self, ts, device, action, user=None, process="explorer.exe", remote_host=None,
            bytes_sent=0, obj=None, label=None):
        return self._emit({"source": "edr", "uuid": self._id(), "ts_ms": int(ts * 1000),
                           "device": device, "user": user, "action": action, "process": process,
                           "remote_host": remote_host, "object": obj,
                           "bytes_sent": int(bytes_sent)}, label)

    def cloud(self, ts, principal, method, resource, ip=None, ok=True, label=None):
        return self._emit({"source": "cloud_audit", "insertId": self._id(), "timestamp": _iso(ts),
                           "principalEmail": principal, "methodName": method,
                           "resourceName": resource, "callerIp": ip,
                           "status": {"code": 0 if ok else 7}}, label)

    def saas(self, ts, actor, app, op, obj, nbytes, ip, label=None):
        return self._emit({"source": "saas", "event_id": self._id(), "time": _iso(ts),
                           "actor": actor, "app": app, "op": op, "object": obj,
                           "bytes": int(nbytes), "ip": ip}, label)

    def dlp(self, ts, user, channel, app, file, severity, label=None):
        return self._emit({"source": "dlp", "incident_id": self._id(), "detected_at": _iso(ts),
                           "user": user, "channel": channel, "app": app, "file": file,
                           "severity": int(severity)}, label)


class Behavior:
    """Poisson-rate normal activity with diurnal and weekly seasonality."""

    def __init__(self, org: Org, em: Emitter, start_ts: int) -> None:
        self.org = org
        self.em = em
        self.rng = em.rng
        self.start_ts = start_ts
        # (user_id, day) -> (loc_id, asn): itineraries and other planned location changes.
        self.location_override: dict[tuple[str, int], tuple[str, int]] = {}
        self.absent: set[tuple[str, int]] = set()   # (user_id, day) with no activity, e.g. flights

    def login_ip(self, user: User, day: int, remote: bool) -> str:
        loc, asn = self.location_override.get(
            (user.user_id, day), (user.home_loc, user.home_asn if remote else ASN_CORPORATE))
        return self.em.geoip.ip_for(asn, loc)

    def user_day(self, user: User, day: int) -> None:
        rng, em = self.rng, self.em
        if user.hire_day is not None and day < user.hire_day:
            return
        if (user.user_id, day) in self.absent:
            return
        weekday = day % 7   # simulation starts on a Monday
        if weekday >= 5 and rng.random() > 0.1:
            return
        prof = DEPT_PROFILE[user.dept]
        loc_id = self.location_override.get((user.user_id, day), (user.home_loc, 0))[0]
        offset = CITIES[loc_id].utc_offset
        hours = 8.5 if weekday < 5 else 2.0
        start = self.start_ts + day * 86400 + (rng.normal(8.5, 0.6) - offset) * 3600
        length = max(1.0, rng.normal(hours, 0.7))
        remote = rng.random() < prof["remote"] and (user.user_id, day) not in self.location_override
        ip = self.login_ip(user, day, remote)
        if remote:
            em.vpn(start - 30, user.account, ip)
        em.auth(start, user.account, user.laptop, ip)
        if rng.random() < 0.5:
            em.auth(start + length * 1800, user.account, user.laptop, ip)
        if user.dept in ("it", "security") and rng.random() < 0.3:
            jump = f"jump-0{1 + int(rng.integers(2))}"
            em.auth(start + rng.uniform(0, length) * 3600, user.account, jump, ip)

        stores = self.org.dept_stores(user.dept)
        fs = f"fs-{user.dept}"
        for h in range(int(np.ceil(length))):
            t0 = start + h * 3600
            for t in t0 + np.sort(rng.uniform(0, 3600, rng.poisson(prof["share"]))):
                ds = self.org.stores[stores[int(rng.integers(len(stores)))]]
                em.edr(t, user.laptop, "share_access", user.account, remote_host=fs, obj=ds.resource)
            for t in t0 + rng.uniform(0, 3600, rng.poisson(prof["saas"])):
                app = SANCTIONED_APPS[int(rng.integers(len(SANCTIONED_APPS)))]
                download = rng.random() < 0.2
                em.saas(t, user.account, app, "download" if download else "view", f"doc-{int(t) % 997}",
                        rng.lognormal(13.5, 0.8) if download else 0, ip)
            for t in t0 + rng.uniform(0, 3600, rng.poisson(0.6)):
                em.edr(t, user.laptop, "process_start", user.account,
                       process=("outlook.exe", "chrome.exe", "excel.exe", "code.exe")[int(rng.integers(4))])
            for t in t0 + rng.uniform(0, 3600, rng.poisson(1.0)):
                em.edr(t, user.laptop, "dns_query", user.account, process="dnscache",
                       remote_host="resolver.cymbal.example", bytes_sent=rng.integers(120, 320))
            if rng.random() < 0.3:
                em.edr(t0 + rng.uniform(0, 3600), user.laptop, "network_connect", user.account,
                       remote_host=fs, bytes_sent=rng.integers(1_000, 50_000))
            if user.dept in ("engineering", "it") and rng.random() < 0.4:
                em.cloud(t0 + rng.uniform(0, 3600), user.account, "compute.instances.list",
                         "projects/${PROJECT_ID}/zones/us-central1-a", ip)
            if rng.random() < 0.02:
                em.auth(t0 + rng.uniform(0, 3600), user.account, user.laptop, ip, ok=False)
        if rng.random() < prof["upload"]:
            em.saas(start + rng.uniform(0, length) * 3600, user.account, "docs.example", "upload",
                    "report.xlsx", rng.lognormal(14.5, 0.7), ip)

    def service_day(self, day: int) -> None:
        rng, em = self.rng, self.em
        corp_ip = em.geoip.ip_for(ASN_CORPORATE, "us-chi")
        base = self.start_ts + day * 86400
        for sa in self.org.sas.values():
            for h in range(24):
                t0 = base + h * 3600
                if sa.purpose == "backup" and h not in (1, 2):
                    continue
                for host in sa.hosts:
                    if rng.random() < 0.7:
                        em.auth(t0 + rng.uniform(0, 3600), sa.account, host, corp_ip, "service")
                for ds_id in sa.stores:
                    if sa.purpose == "backup" or rng.random() < 0.5:
                        em.cloud(t0 + rng.uniform(0, 3600), sa.account, "datastore.read",
                                 self.org.stores[ds_id].resource, corp_ip)
                if sa.purpose == "ci_cd":
                    for t in t0 + rng.uniform(0, 3600, rng.poisson(1.5)):
                        em.cloud(t, sa.account, "storage.objects.create",
                                 "projects/${PROJECT_ID}/buckets/artifacts", corp_ip)
        for host in self.org.hosts.values():
            if host.kind != "server":
                continue
            for t in base + rng.uniform(0, 86400, rng.poisson(12)):
                em.edr(t, host.host_id, "dns_query", process="resolver",
                       remote_host="resolver.cymbal.example", bytes_sent=rng.integers(120, 320))
            peers = {"etl": ("db-01", "db-02", "db-03"), "finance_app": ("db-01",),
                     "build": ("bld-01",)}.get(host.role, ())
            for dst in peers:
                if dst != host.host_id:
                    for t in base + rng.uniform(0, 86400, rng.poisson(6)):
                        em.edr(t, host.host_id, "network_connect", process="worker",
                               remote_host=dst, bytes_sent=rng.integers(10_000, 500_000))
