"""Normalized event schema (design §9.1) and Bigtable row-key helpers (§9.3)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime

SOURCE_TYPES = ("auth", "vpn", "edr", "cloud_audit", "saas", "dlp")
ENTITY_PREFIX = {"user": "u", "sa": "sa", "host": "h"}
MAX_TS_MS = 2**63 - 1
SHARD_COUNT = 16


@dataclass(slots=True)
class Geo:
    country: str
    city: str
    lat: float
    lon: float
    loc_id: str


@dataclass(slots=True)
class NormalizedEvent:
    """Common schema written to the hot store. Never carries ground-truth labels.

    ``ts`` is epoch seconds (UTC). ``logon_type`` is an extension of the design
    schema; it distinguishes interactive logons from network and service logons.
    """

    event_id: str
    ts: int
    source_type: str
    activity: str
    outcome: str
    user_id: str | None = None
    account: str | None = None
    entity_type: str = "host"
    src_host: str | None = None
    dst_host: str | None = None
    src_ip: str | None = None
    asn: int | None = None
    geo: Geo | None = None
    app: str | None = None
    resource: str | None = None
    process: str | None = None
    bytes_out: int = 0
    bytes_in: int = 0
    severity: int = 0
    logon_type: str | None = None
    extra: dict = field(default_factory=dict)

    @property
    def primary_entity(self) -> tuple[str, str]:
        """(entity_type, entity_id) the event is filed under in Bigtable."""
        if self.user_id:
            return self.entity_type, self.user_id
        return "host", self.src_host or "unknown"

    @property
    def is_interactive_logon(self) -> bool:
        return (
            self.activity in ("logon", "vpn_connect")
            and self.outcome == "success"
            and self.logon_type == "interactive"
        )

    def to_dict(self) -> dict:
        d = asdict(self)
        d["ts"] = iso(self.ts)
        return d


def iso(ts: int) -> str:
    return datetime.fromtimestamp(ts, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def bigtable_row_key(entity_type: str, entity_id: str, ts: int, shard: int = 0) -> str:
    """``{type}#{id}#{shard:02d}#{inverted_ts_ms:019d}``; newest rows sort first."""
    if not 0 <= shard < SHARD_COUNT:
        raise ValueError(f"shard must be in [0, {SHARD_COUNT})")
    inverted = MAX_TS_MS - ts * 1000
    return f"{ENTITY_PREFIX[entity_type]}#{entity_id}#{shard:02d}#{inverted:019d}"


def shard_for(event_id: str, events_per_second: float, hot_threshold: float = 50.0) -> int:
    """Hot entities spread over 16 shards; everything else stays on shard 00."""
    if events_per_second <= hot_threshold:
        return 0
    return sum(event_id.encode()) % SHARD_COUNT


def parse_row_key(key: str) -> tuple[str, str, int, int]:
    """Inverse of :func:`bigtable_row_key` -> (prefix, entity_id, shard, ts)."""
    prefix, entity_id, shard, inverted = key.split("#")
    return prefix, entity_id, int(shard), (MAX_TS_MS - int(inverted)) // 1000
