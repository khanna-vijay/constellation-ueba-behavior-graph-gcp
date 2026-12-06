"""In-memory equivalent of the ``BehaviorGraph`` property graph (§9.2).

``blast_radius`` answers the same question as ``sql/spanner/queries/blast_radius.gql``:
crown jewels reachable from an entity in at most k directed hops, one shortest
path per data store (``ANY SHORTEST``).
"""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field

from constellation.generator.org import Org

ENTITLEMENT_LABELS = frozenset({"MEMBER_OF", "CAN_ACCESS", "GROUP_CAN_ACCESS", "RUNS_AS"})
BEHAVIORAL_LABELS = frozenset({"LOGGED_INTO", "SA_LOGGED_INTO", "CONNECTS_TO", "ACCESSED",
                               "SA_ACCESSED", "USED_APP", "LOGGED_IN_FROM"})
NODE_TABLES = ("Users", "ServiceAccounts", "Hosts", "UserGroups", "Apps", "DataStores", "Locations")


@dataclass(slots=True)
class Edge:
    label: str
    src: str
    dst: str
    first_seen: int | None = None   # None for entitlement edges
    last_seen: int | None = None
    props: dict = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class BlastHit:
    ds_id: str
    sensitivity: str
    hops: int
    path: tuple[Edge, ...]
    newly_used: bool             # path contains a behavioral edge first seen after ``new_since``

    def path_str(self) -> str:
        if not self.path:
            return self.ds_id
        return " ".join([self.path[0].src] + [f"-{e.label}-> {e.dst}" for e in self.path])


class BehaviorGraph:
    def __init__(self) -> None:
        self.nodes: dict[str, str] = {}                     # id -> node table
        self.props: dict[str, dict] = {}
        self.out: dict[str, dict[tuple[str, str], Edge]] = defaultdict(dict)

    def add_node(self, node_id: str, table: str, **props) -> None:
        if table not in NODE_TABLES:
            raise ValueError(f"unknown node table {table}")
        self.nodes[node_id] = table
        self.props[node_id] = props

    def upsert_edge(self, label: str, src: str, dst: str, ts: int | None = None,
                    props: dict | None = None) -> bool:
        """Blind upsert: sets ``first_seen`` once and ``last_seen`` always. True if new."""
        if src not in self.nodes or dst not in self.nodes:
            return False
        key = (label, dst)
        edge = self.out[src].get(key)
        if edge is None:
            self.out[src][key] = Edge(label, src, dst, ts, ts, dict(props or {}))
            return True
        if ts is not None:
            edge.last_seen = ts
        return False

    def edges(self, label: str | None = None) -> list[Edge]:
        return [e for es in self.out.values() for e in es.values() if label in (None, e.label)]

    def _bfs(self, start: str, max_hops: int):
        """Yield (node, path) in shortest-path order over directed edges."""
        seen = {start}
        q: deque[tuple[str, tuple[Edge, ...]]] = deque([(start, ())])
        while q:
            node, path = q.popleft()
            yield node, path
            if len(path) == max_hops:
                continue
            for edge in self.out.get(node, {}).values():
                if edge.dst not in seen:
                    seen.add(edge.dst)
                    q.append((edge.dst, path + (edge,)))

    def blast_radius(self, entity_id: str, max_hops: int = 3, new_since: int | None = None,
                     limit: int = 25) -> list[BlastHit]:
        hits = []
        for node, path in self._bfs(entity_id, max_hops):
            if path and self.nodes.get(node) == "DataStores" and self.props[node].get("crown_jewel"):
                newly = new_since is not None and any(
                    e.first_seen is not None and e.first_seen >= new_since for e in path)
                hits.append(BlastHit(node, self.props[node]["sensitivity"], len(path), path, newly))
        return sorted(hits, key=lambda h: (h.hops, h.ds_id))[:limit]

    def shortest_path(self, src: str, dst: str, max_hops: int = 6) -> tuple[Edge, ...] | None:
        for node, path in self._bfs(src, max_hops):
            if node == dst:
                return path
        return None


def graph_from_org(org: Org) -> BehaviorGraph:
    """Load nodes and entitlement edges (what an entity *may* do)."""
    g = BehaviorGraph()
    for u in org.users.values():
        g.add_node(u.user_id, "Users", dept=u.dept, region=u.region, hr_status=u.hr_status)
    for s in org.sas.values():
        g.add_node(s.sa_id, "ServiceAccounts", purpose=s.purpose, owner_id=s.owner_id)
    for h in org.hosts.values():
        g.add_node(h.host_id, "Hosts", kind=h.kind, tier=h.tier)
    for gid, privileged in org.groups.items():
        g.add_node(gid, "UserGroups", privileged=privileged)
    for app, sanctioned in org.apps.items():
        g.add_node(app, "Apps", sanctioned=sanctioned)
    for d in org.stores.values():
        g.add_node(d.ds_id, "DataStores", sensitivity=d.sensitivity, crown_jewel=d.crown_jewel)
    for uid, gid in org.member_of:
        g.upsert_edge("MEMBER_OF", uid, gid)
    for gid, ds in org.group_can_access:
        g.upsert_edge("GROUP_CAN_ACCESS", gid, ds)
    for host, sa in org.runs_as():
        g.upsert_edge("RUNS_AS", host, sa)
    return g
