"""Generator entry point: ``generate(GeneratorConfig(seed=42))`` -> :class:`Dataset`."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from constellation.generator.behaviors import Behavior, Emitter
from constellation.generator.org import Org, build_org
from constellation.generator.scenarios import Episode, ScenarioContext, inject_all
from constellation.geo import GeoIpTable

# Monday 2026-11-02 00:00 UTC.
EPOCH = int(datetime(2026, 11, 2, tzinfo=UTC).timestamp())


@dataclass(frozen=True)
class GeneratorConfig:
    seed: int = 42
    n_users: int = 120
    days: int = 24
    training_days: int = 10         # baselines and peer groups are fitted on these days
    episodes_per_class: int = 8
    start_ts: int = EPOCH

    @property
    def detection_start(self) -> int:
        return self.start_ts + self.training_days * 86400

    @property
    def end_ts(self) -> int:
        return self.start_ts + self.days * 86400


@dataclass
class Dataset:
    config: GeneratorConfig
    org: Org
    geoip: GeoIpTable
    raw_events: list[dict]            # source-native shapes, each with an ``_label``
    episodes: list[Episode] = field(default_factory=list)

    def labels(self) -> dict[str, dict]:
        """Ground truth by raw event id. For evaluation only, never for detectors."""
        out = {}
        for ev in self.raw_events:
            eid = ev.get("event_id") or ev.get("id") or ev.get("uuid") or ev.get("insertId") \
                or ev.get("incident_id")
            out[eid] = ev["_label"]
        return out

    def write(self, out_dir: str | Path) -> None:
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        with (out / "raw_events.jsonl").open("w") as f:
            for ev in self.raw_events:
                f.write(json.dumps(ev) + "\n")
        (out / "episodes.json").write_text(json.dumps([asdict(e) for e in self.episodes], indent=1))


def generate(cfg: GeneratorConfig = GeneratorConfig()) -> Dataset:
    if cfg.days - cfg.training_days < 8:
        raise ValueError("need at least 8 detection days (S4 runs for a week)")
    rng = np.random.default_rng(cfg.seed)
    n = cfg.episodes_per_class
    org = build_org(rng, cfg.n_users, n_ci=n, n_fin=n)
    em = Emitter(rng, GeoIpTable())
    behavior = Behavior(org, em, cfg.start_ts)
    ctx = ScenarioContext(org, behavior, rng, cfg.start_ts, cfg.training_days + 1, cfg.days - 1)
    episodes = inject_all(ctx, n)

    for day in range(cfg.days):
        for user in list(org.users.values()):
            behavior.user_day(user, day)
        behavior.service_day(day)

    events = [e for e in em.events if _ts(e) < cfg.end_ts]
    events.sort(key=_ts)
    return Dataset(cfg, org, em.geoip, events, episodes)


def _ts(ev: dict) -> float:
    """Sort key across the source-native time formats."""
    if "ts_ms" in ev:
        return ev["ts_ms"] / 1000
    if isinstance(ev.get("timestamp"), int):
        return ev["timestamp"]
    raw = ev.get("time") or ev.get("timestamp") or ev.get("detected_at")
    return datetime.strptime(raw, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=UTC).timestamp()
