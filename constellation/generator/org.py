"""Synthetic organization: users, hosts, service accounts, groups, apps and data stores."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from constellation.geo import REGION_CITIES, residential_asn

DOMAIN = "cymbal.example"
SVC_DOMAIN = "svc.cymbal.example"

# share_rate / saas_rate are per working hour; upload_rate is per working day.
DEPT_PROFILE: dict[str, dict[str, float]] = {
    "engineering": {"share": 0.3, "saas": 1.5, "upload": 0.30, "remote": 0.5},
    "finance":     {"share": 1.2, "saas": 1.2, "upload": 0.25, "remote": 0.3},
    "sales":       {"share": 0.4, "saas": 2.5, "upload": 0.30, "remote": 0.6},
    "marketing":   {"share": 0.5, "saas": 2.0, "upload": 0.40, "remote": 0.5},
    "hr":          {"share": 0.8, "saas": 1.5, "upload": 0.20, "remote": 0.3},
    "legal":       {"share": 1.0, "saas": 1.0, "upload": 0.20, "remote": 0.3},
    "it":          {"share": 0.6, "saas": 1.0, "upload": 0.15, "remote": 0.4},
    "security":    {"share": 0.4, "saas": 1.0, "upload": 0.10, "remote": 0.4},
    "support":     {"share": 0.3, "saas": 3.0, "upload": 0.20, "remote": 0.5},
    "operations":  {"share": 0.7, "saas": 1.2, "upload": 0.20, "remote": 0.3},
    "research":    {"share": 0.5, "saas": 1.0, "upload": 0.30, "remote": 0.5},
    "procurement": {"share": 0.9, "saas": 1.5, "upload": 0.20, "remote": 0.3},
}
DEPARTMENTS = tuple(DEPT_PROFILE)
SANCTIONED_APPS = ("mail.example", "docs.example", "crm.example", "wiki.example",
                   "hr-portal.example", "chat.example", "tickets.example")
UNSANCTIONED_APPS = ("filedrop.example", "personalcloud.example", "pastebox.example")

# (ds_id, host_id, sensitivity, groups with access)
CROWN_JEWELS = (
    ("payroll-db", "db-01", "crown_jewel", ("g-hr", "g-admins")),
    ("crm-db", "db-02", "crown_jewel", ("g-sales", "g-admins")),
    ("customer-pii", "db-03", "crown_jewel", ("g-admins",)),
    ("finance-ledger", "fs-finance", "crown_jewel", ("g-finance", "g-admins")),
    ("source-code", "bld-01", "crown_jewel", ("g-engineering", "g-admins")),
)


@dataclass(slots=True)
class User:
    user_id: str
    account: str
    dept: str
    region: str
    home_loc: str
    home_asn: int
    title: str
    manager_id: str | None
    laptop: str
    privileged: bool = False
    hr_status: str = "active"
    hire_day: int | None = None   # None = employed before the simulation starts


@dataclass(slots=True)
class Host:
    host_id: str
    kind: str      # laptop | server | vdi
    tier: int      # 1 (most critical) .. 4
    os: str
    role: str = ""


@dataclass(slots=True)
class ServiceAccount:
    sa_id: str
    account: str
    purpose: str
    owner_id: str
    hosts: tuple[str, ...]           # hosts it runs on (RUNS_AS)
    stores: tuple[str, ...]          # data stores it reads in normal operation


@dataclass(slots=True)
class DataStore:
    ds_id: str
    host_id: str
    sensitivity: str
    resource: str

    @property
    def crown_jewel(self) -> bool:
        return self.sensitivity == "crown_jewel"


@dataclass
class Org:
    users: dict[str, User] = field(default_factory=dict)
    hosts: dict[str, Host] = field(default_factory=dict)
    sas: dict[str, ServiceAccount] = field(default_factory=dict)
    groups: dict[str, bool] = field(default_factory=dict)            # group_id -> privileged
    stores: dict[str, DataStore] = field(default_factory=dict)
    apps: dict[str, bool] = field(default_factory=dict)              # app -> sanctioned
    member_of: list[tuple[str, str]] = field(default_factory=list)
    group_can_access: list[tuple[str, str]] = field(default_factory=list)
    hr_changes: list[tuple[int, str, str]] = field(default_factory=list)  # (ts, user, status)

    def account_index(self) -> dict[str, tuple[str, str]]:
        idx = {u.account: ("user", u.user_id) for u in self.users.values()}
        idx.update({s.account: ("sa", s.sa_id) for s in self.sas.values()})
        return idx

    def resource_index(self) -> dict[str, str]:
        return {d.resource: d.ds_id for d in self.stores.values()}

    def dept_stores(self, dept: str) -> list[str]:
        host = f"fs-{dept}"
        return [d.ds_id for d in self.stores.values() if d.host_id == host and not d.crown_jewel]

    def runs_as(self) -> list[tuple[str, str]]:
        return [(h, s.sa_id) for s in self.sas.values() for h in s.hosts]

    def users_in(self, region: str | None = None, dept: str | None = None) -> list[User]:
        return [u for u in self.users.values() if u.hire_day is None
                and (region is None or u.region == region) and (dept is None or u.dept == dept)]


def _store(org: Org, ds_id: str, host: str, sensitivity: str) -> None:
    org.stores[ds_id] = DataStore(ds_id, host, sensitivity, f"\\\\{host}\\{ds_id}")


def build_org(rng: np.random.Generator, n_users: int = 120, n_ci: int = 3, n_fin: int = 2) -> Org:
    """Build a deterministic org for the given RNG.

    ``n_ci`` and ``n_fin`` size the CI service-account and finance-server pools, which
    scenarios S3 and S4 draw distinct actors from.
    """
    if n_users < 24:
        raise ValueError("n_users must be >= 24 (two users per department)")
    org = Org()
    org.apps = {a: True for a in SANCTIONED_APPS} | {a: False for a in UNSANCTIONED_APPS}

    # Servers.
    for dept in DEPARTMENTS:
        org.hosts[f"fs-{dept}"] = Host(f"fs-{dept}", "server", 2, "linux", "file_server")
    for i in (1, 2, 3):
        org.hosts[f"bld-0{i}"] = Host(f"bld-0{i}", "server", 2, "linux", "build")
        org.hosts[f"db-0{i}"] = Host(f"db-0{i}", "server", 1, "linux", "database")
    for i in (1, 2):
        org.hosts[f"etl-0{i}"] = Host(f"etl-0{i}", "server", 1, "linux", "etl")
        org.hosts[f"jump-0{i}"] = Host(f"jump-0{i}", "server", 2, "linux", "jump")
        org.hosts[f"vdi-0{i}"] = Host(f"vdi-0{i}", "vdi", 3, "windows", "vdi")
    fin_hosts = [f"fin-app-{i:02d}" for i in range(1, max(2, n_fin) + 1)]
    for h in fin_hosts:
        org.hosts[h] = Host(h, "server", 1, "windows", "finance_app")

    # Groups and data stores.
    org.groups = {f"g-{d}": False for d in DEPARTMENTS} | {"g-admins": True}
    for dept in DEPARTMENTS:
        _store(org, f"{dept}-shared", f"fs-{dept}", "internal")
        _store(org, f"{dept}-restricted", f"fs-{dept}", "confidential")
        org.group_can_access += [(f"g-{dept}", f"{dept}-shared"), (f"g-{dept}", f"{dept}-restricted")]
    for ds_id, host, sens, groups in CROWN_JEWELS:
        _store(org, ds_id, host, sens)
        org.group_can_access += [(g, ds_id) for g in groups]

    # Users: two per department guaranteed, the rest spread at random.
    regions = tuple(REGION_CITIES)
    depts = list(DEPARTMENTS) * 2 + list(rng.choice(DEPARTMENTS, n_users - 2 * len(DEPARTMENTS)))
    managers: dict[str, str] = {}
    for i, dept in enumerate(depts, start=1):
        uid = f"u-{i:05d}"
        region = regions[int(rng.integers(len(regions)))]
        loc = REGION_CITIES[region][int(rng.integers(2))]
        laptop = f"lt-{i:05d}"
        org.hosts[laptop] = Host(laptop, "laptop", 4, "windows" if rng.random() < 0.7 else "macos")
        privileged = dept in ("it", "security") and rng.random() < 0.5
        org.users[uid] = User(
            user_id=uid, account=f"user{i:05d}@{DOMAIN}", dept=dept, region=region, home_loc=loc,
            home_asn=residential_asn(loc, int(rng.integers(2))),
            title=f"{dept.title()} {'Manager' if dept not in managers else 'Specialist'}",
            manager_id=managers.get(dept), laptop=laptop, privileged=privileged,
        )
        managers.setdefault(dept, uid)
        org.member_of.append((uid, f"g-{dept}"))
        if privileged:
            org.member_of.append((uid, "g-admins"))

    # Service accounts with owners in engineering / IT.
    owners = [u.user_id for u in org.users.values() if u.dept in ("engineering", "it")]
    backup_hosts = [f"fs-{d}" for d in DEPARTMENTS]

    def sa(sa_id: str, purpose: str, hosts: tuple[str, ...], stores: tuple[str, ...]) -> None:
        owner = owners[int(rng.integers(len(owners)))]
        org.sas[sa_id] = ServiceAccount(sa_id, f"{sa_id}@{SVC_DOMAIN}", purpose, owner, hosts, stores)

    for i in range(1, max(3, n_ci) + 1):
        sa(f"sa-ci-{i:02d}", "ci_cd", (f"bld-0{1 + (i - 1) % 3}",), ("source-code",) if i == 1 else ())
    sa("sa-etl-01", "etl", ("etl-01", *fin_hosts[0::2]), ("crm-db", "finance-ledger", "payroll-db"))
    sa("sa-etl-02", "etl", ("etl-02", *fin_hosts[1::2]), ("customer-pii", "crm-db"))
    for i in range(4):
        chunk = tuple(backup_hosts[i::4])
        stores = tuple(d.ds_id for d in org.stores.values() if d.host_id in chunk)
        sa(f"sa-backup-0{i + 1}", "backup", chunk, stores)
    sa("sa-int-01", "integration", ("db-02",), ("crm-db",))
    return org
