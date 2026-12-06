"""Match cases to labelled episodes and build the scorecard."""

from __future__ import annotations

from dataclasses import dataclass, field

from constellation.eval.metrics import bootstrap_median, fmt_ci, wilson
from constellation.features import DAY
from constellation.generator.scenarios import Episode
from constellation.risk_engine import Case

ATTACKS = ("s1", "s2", "s3", "s4")
NAMES = {"s1": "S1 credential compromise", "s2": "S2 insider exfiltration",
         "s3": "S3 service-account abuse", "s4": "S4 low-and-slow", "s5": "S5 benign look-alikes"}
MATCH_GRACE_S = DAY   # a case counts until 24 h after the episode ends


def matches(case: Case, ep: Episode) -> bool:
    return case.entity[1] in ep.entities and ep.start <= case.opened_at <= ep.end + MATCH_GRACE_S


@dataclass
class Scorecard:
    recall: dict[str, tuple[float, float, float]] = field(default_factory=dict)
    detected: dict[str, tuple[int, int]] = field(default_factory=dict)
    mttd_s: dict[str, tuple[float, float, float]] = field(default_factory=dict)
    precision: tuple[float, float, float] = (float("nan"), 0.0, 1.0)
    s5_false: tuple[int, int] = (0, 0)
    s5_rate: tuple[float, float, float] = (float("nan"), 0.0, 1.0)
    background_fp: int = 0
    background_per_1k_entity_days: float = 0.0
    n_cases: int = 0
    case_episode: dict[int, str] = field(default_factory=dict)

    def overall_recall(self) -> tuple[float, float, float]:
        k = sum(d for d, _ in self.detected.values())
        n = sum(t for _, t in self.detected.values())
        return wilson(k, n)

    def render(self) -> str:
        lines = ["Constellation scorecard", "=" * 64,
                 f"{'scenario':<28}{'detected':>10}  {'recall [95% Wilson]':<22}MTTD median [95% CI]"]
        for s in ATTACKS:
            k, n = self.detected.get(s, (0, 0))
            m = self.mttd_s.get(s)
            mttd = "n/a" if not m else (
                f"{m[0] / 3600:.1f} h [{m[1] / 3600:.1f}, {m[2] / 3600:.1f}]" if m[0] > 3600
                else f"{m[0]:.0f} s [{m[1]:.0f}, {m[2]:.0f}]")
            lines.append(f"{NAMES[s]:<28}{f'{k}/{n}':>10}  {fmt_ci(self.recall[s]):<22}{mttd}")
        lines += [
            "-" * 64,
            f"{'overall recall (S1-S4)':<28}{'':>10}  {fmt_ci(self.overall_recall())}",
            f"{'case precision':<28}{'':>10}  {fmt_ci(self.precision)}",
            f"{'S5 false cases':<28}{f'{self.s5_false[0]}/{self.s5_false[1]}':>10}  {fmt_ci(self.s5_rate)}",
            f"{'background FP cases':<28}{self.background_fp:>10}  "
            f"{self.background_per_1k_entity_days:.2f} per 1,000 entity-days",
            f"{'cases opened':<28}{self.n_cases:>10}",
        ]
        return "\n".join(lines)


def score(cases: list[Case], episodes: list[Episode], n_entities: int, detection_days: int,
          seed: int = 0) -> Scorecard:
    sc = Scorecard(n_cases=len(cases))
    tp_cases = 0
    for case in cases:
        ep = next((e for e in episodes if matches(case, e)), None)
        if ep is None:
            sc.background_fp += 1
            continue
        sc.case_episode[case.case_id] = ep.episode_id
        tp_cases += ep.malicious
    for s in ATTACKS:
        eps = [e for e in episodes if e.scenario == s]
        delays = []
        for ep in eps:
            hit = [c for c in cases if matches(c, ep)]
            if hit:
                delays.append(max(0, min(c.opened_at for c in hit) - ep.start))
        sc.detected[s] = (len(delays), len(eps))
        sc.recall[s] = wilson(len(delays), len(eps))
        if delays:
            sc.mttd_s[s] = bootstrap_median(delays, seed=seed)
    benign = [e for e in episodes if e.scenario == "s5"]
    k = sum(any(matches(c, e) for c in cases) for e in benign)
    sc.s5_false, sc.s5_rate = (k, len(benign)), wilson(k, len(benign))
    sc.precision = wilson(tp_cases, len(cases))
    sc.background_per_1k_entity_days = 1000 * sc.background_fp / max(1, n_entities * detection_days)
    return sc
