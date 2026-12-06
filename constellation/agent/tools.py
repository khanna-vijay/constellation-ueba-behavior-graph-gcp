"""Read-only investigation tools. Each returns ``{status, data, query_id}`` and never raises.

They mirror the allow-listed ``SpannerToolset`` queries and Bigtable reads of §8.9;
here they read the in-memory pipeline state instead.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from constellation.features import FeatureStore
from constellation.graph import BehaviorGraph
from constellation.risk_engine import Case
from constellation.schema import iso


@dataclass(frozen=True)
class ToolResult:
    status: str
    data: Any
    query_id: str


@dataclass
class InvestigationTools:
    cases: dict[int, Case]
    graph: BehaviorGraph
    features: FeatureStore
    _n: int = field(default=0, init=False)
    log: list[ToolResult] = field(default_factory=list, init=False)

    def _result(self, fn) -> ToolResult:
        self._n += 1
        qid = f"q-{self._n:03d}"
        try:
            res = ToolResult("ok", fn(), qid)
        except Exception as exc:   # tools report errors as data, never raise
            res = ToolResult("error", {"message": str(exc)}, qid)
        self.log.append(res)
        return res

    def case_timeline(self, case_id: int) -> ToolResult:
        def run():
            case = self.cases[case_id]
            return {"case_id": case_id, "entity": f"{case.entity[0]}:{case.entity[1]}",
                    "opened_at": iso(case.opened_at), "risk_score": case.risk_score,
                    "events": [{"ts": iso(c.ts), "signal": c.signal, "points": c.points,
                                "reason": c.reason} for c in case.contributions]}
        return self._result(run)

    def blast_radius(self, entity_id: str, max_hops: int = 3) -> ToolResult:
        def run():
            return [{"ds_id": h.ds_id, "sensitivity": h.sensitivity, "hops": h.hops,
                     "path": h.path_str()} for h in self.graph.blast_radius(entity_id, max_hops)]
        return self._result(run)

    def entity_features(self, entity_type: str, entity_id: str, ts: int) -> ToolResult:
        def run():
            row = self.features.current_hour((entity_type, entity_id), ts)
            return {"events": row.events, "share_accesses": row.share_accesses,
                    "bytes_out": row.bytes_out, "distinct_hosts": row.distinct_hosts}
        return self._result(run)
