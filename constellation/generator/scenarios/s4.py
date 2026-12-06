"""S4: low-and-slow DNS-tunnel-like exfiltration (~2 MB/day) from a finance server."""

from __future__ import annotations

from constellation.generator.scenarios import Episode, ScenarioContext


def inject(ctx: ScenarioContext, n: int) -> Episode:
    rng, em, org = ctx.rng, ctx.em, ctx.org
    ep_id = f"s4-{n:03d}"
    pool = [h for h, v in org.hosts.items() if v.role == "finance_app" and h not in ctx.used]
    if not pool:
        raise RuntimeError("not enough finance servers; raise n_fin")
    host = pool[0]
    ctx.used.add(host)
    onset = ctx.day(max(ctx.first_day, ctx.last_day - 7))
    daily = rng.uniform(1.6e6, 2.4e6)
    tunnel = f"t{n}.cdn-sync.example"
    step, first, last = 0, None, 0
    for day in range(onset, ctx.last_day + 1):
        k = int(rng.integers(40, 80))
        for t in sorted(ctx.start_ts + day * 86400 + rng.uniform(0, 86400, k)):
            step += 1
            em.edr(t, host, "dns_query", process="svchelper.exe", remote_host=tunnel,
                   bytes_sent=daily / k * rng.uniform(0.8, 1.2),
                   label=ctx.label(ep_id, "s4", True, step))
            first, last = min(first or t, t), max(last, t)
    return Episode(ep_id, "s4", f"{daily / 1e6:.1f}MB-per-day", True, (host,), int(first), int(last))
