"""Scenario library S1-S5 (§9.6). Each module exposes ``inject(ctx, n) -> Episode``.

Injectors run *before* normal behavior is emitted, so they can change itineraries,
HR status or hire dates that normal behavior must respect.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from constellation.generator.behaviors import Behavior, Emitter
from constellation.generator.org import Org, User
from constellation.geo import CITIES


@dataclass(frozen=True, slots=True)
class Episode:
    episode_id: str
    scenario: str            # s1..s5
    variant: str
    malicious: bool
    entities: tuple[str, ...]
    start: int               # first malicious (or look-alike) event, epoch seconds
    end: int


@dataclass
class ScenarioContext:
    org: Org
    behavior: Behavior
    rng: np.random.Generator
    start_ts: int
    first_day: int           # first day episodes may start (inclusive)
    last_day: int            # last simulated day (inclusive)
    used: set[str] = field(default_factory=set)

    @property
    def em(self) -> Emitter:
        return self.behavior.em

    def label(self, ep_id: str, scenario: str, malicious: bool, step: int) -> dict:
        return {"scenario": scenario, "episode": ep_id, "malicious": malicious, "step": step}

    def day(self, latest: int | None = None) -> int:
        return int(self.rng.integers(self.first_day, (latest or self.last_day) + 1))

    def work_ts(self, user: User, day: int, local_hour: float) -> int:
        off = CITIES[user.home_loc].utc_offset
        return int(self.start_ts + day * 86400 + (local_hour - off) * 3600)

    def pick_user(self, region: str | None = None, dept: str | None = None) -> User:
        pool = [u for u in self.org.users_in(region, dept) if u.user_id not in self.used]
        if not pool:
            pool = [u for u in self.org.users_in() if u.user_id not in self.used]
        if not pool:
            raise RuntimeError("not enough users for the requested episodes; raise n_users")
        user = pool[int(self.rng.integers(len(pool)))]
        self.used.add(user.user_id)
        return user

    def weekday(self, day: int) -> int:
        """Shift ``day`` forward to the next weekday, staying within the simulation."""
        while day % 7 >= 5 and day < self.last_day:
            day += 1
        return day


def inject_all(ctx: ScenarioContext, episodes_per_class: int) -> list[Episode]:
    from constellation.generator.scenarios import s1, s2, s3, s4, s5

    out: list[Episode] = []
    for mod in (s1, s2, s3, s4, s5):
        out += [mod.inject(ctx, i) for i in range(episodes_per_class)]
    return out
