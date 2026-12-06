"""Command line: ``constellation {generate,score,evaluate,demo}``. Runs fully offline."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from constellation.agent import InvestigationTools, get_investigator, get_translator
from constellation.eval.score import score
from constellation.generator import GeneratorConfig, generate
from constellation.pipeline import run_pipeline
from constellation.schema import iso


def _config(a: argparse.Namespace) -> GeneratorConfig:
    return GeneratorConfig(seed=a.seed, n_users=a.users, days=a.days,
                           training_days=a.training_days, episodes_per_class=a.episodes)


def _run(a: argparse.Namespace):
    cfg = _config(a)
    ds = generate(cfg)
    res = run_pipeline(ds)
    sc = score(res.cases, ds.episodes, len(res.features.entities()), cfg.days - cfg.training_days,
               seed=cfg.seed)
    return cfg, ds, res, sc


def cmd_generate(a: argparse.Namespace) -> None:
    ds = generate(_config(a))
    ds.write(a.out)
    print(f"wrote {len(ds.raw_events):,} raw events and {len(ds.episodes)} episodes to {a.out}")


def cmd_score(a: argparse.Namespace) -> None:
    _, _, res, _ = _run(a)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    with (out / "cases.jsonl").open("w") as f:
        for c in res.cases:
            f.write(json.dumps({
                "case_id": c.case_id, "entity_id": c.entity[1], "entity_type": c.entity[0],
                "opened_at": iso(c.opened_at), "risk_score": c.risk_score,
                "scenario_guess": c.scenario_guess,
                "events": [{"seq": i, "ts": iso(x.ts), "signal": x.signal, "points": x.points,
                            "reason": x.reason} for i, x in enumerate(c.contributions)],
            }, ensure_ascii=False) + "\n")
    print(f"{res.events:,} events -> {len(res.cases)} cases -> {out / 'cases.jsonl'}")


def cmd_evaluate(a: argparse.Namespace) -> None:
    cfg, ds, res, sc = _run(a)
    print(f"seed={cfg.seed} users={cfg.n_users} days={cfg.days} events={res.events:,} "
          f"peer_groups k={res.peers.k if res.peers else '-'} edge_upserts={res.edge_upserts:,}\n")
    print(sc.render())
    if a.ablation:
        base = run_pipeline(ds, peer_enabled=False)
        ab = score(base.cases, ds.episodes, len(base.features.entities()),
                   cfg.days - cfg.training_days, seed=cfg.seed)
        print("\nAblation: without online peer deviation")
        print(f"  overall recall {sc.overall_recall()[0]:.2f} -> {ab.overall_recall()[0]:.2f}; "
              f"S5 false cases {sc.s5_false[0]} -> {ab.s5_false[0]}; "
              f"background FP {sc.background_fp} -> {ab.background_fp}")


def cmd_demo(a: argparse.Namespace) -> None:
    _, ds, res, sc = _run(a)
    print(sc.render())
    if not res.cases:
        print("\nno cases opened")
        return
    by_ep = {c.case_id: sc.case_episode.get(c.case_id, "") for c in res.cases}
    case = next((c for c in res.cases if by_ep[c.case_id].startswith("s1")), res.cases[0])
    tools = InvestigationTools({c.case_id: c for c in res.cases}, res.graph, res.features)
    narrative = get_investigator().narrate(case, tools)
    print(f"\nCase {case.case_id} ({case.scenario_guess}, risk {case.risk_score:g})")
    print("-" * 64)
    for c in case.contributions[:8]:
        print(f"  {iso(c.ts)}  {c.reason}")
    print("\nNarrative (en)\n" + narrative.summary)
    print("ATT&CK: " + ", ".join(narrative.attack_techniques))
    print("Recommended: " + " ".join(narrative.recommended_actions))
    if a.lang != "en":
        print(f"\nNarrative ({a.lang})\n" + get_translator().translate(narrative.summary, a.lang))


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="constellation", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, fn, help_ in (("generate", cmd_generate, "write synthetic raw events and labels"),
                            ("score", cmd_score, "run the pipeline and write cases"),
                            ("evaluate", cmd_evaluate, "print the scorecard"),
                            ("demo", cmd_demo, "scorecard plus one case narrative")):
        sp = sub.add_parser(name, help=help_)
        sp.set_defaults(fn=fn)
        sp.add_argument("--seed", type=int, default=7)
        sp.add_argument("--users", type=int, default=120)
        sp.add_argument("--days", type=int, default=24)
        sp.add_argument("--training-days", type=int, default=10)
        sp.add_argument("--episodes", type=int, default=8, help="episodes per scenario class")
        if name in ("generate", "score"):
            sp.add_argument("--out", default="data")
        if name == "evaluate":
            sp.add_argument("--ablation", action="store_true", help="also run without peer deviation")
        if name == "demo":
            sp.add_argument("--lang", default="ja", choices=("en", "ja", "ar", "es", "de"))
    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
