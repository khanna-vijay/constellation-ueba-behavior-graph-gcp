"""S3: CI service account used interactively, lateral movement to a crown-jewel path."""

from __future__ import annotations

from constellation.generator.scenarios import Episode, ScenarioContext
from constellation.geo import ASN_CORPORATE


def inject(ctx: ScenarioContext, n: int) -> Episode:
    rng, em, org = ctx.rng, ctx.em, ctx.org
    ep_id = f"s3-{n:03d}"
    pool = [s for s in org.sas.values() if s.purpose == "ci_cd" and s.sa_id not in ctx.used]
    if not pool:
        raise RuntimeError("not enough CI service accounts; raise n_ci")
    sa = pool[0]
    ctx.used.add(sa.sa_id)
    day = ctx.day(ctx.last_day - 1)
    t0 = int(ctx.start_ts + day * 86400 + rng.uniform(0, 22) * 3600)
    jump = f"jump-0{1 + n % 2}"
    target = ("etl-01", "etl-02")[n % 2]
    runs_as = next(s for s in org.sas.values() if target in s.hosts)
    ip = em.geoip.ip_for(ASN_CORPORATE, "us-chi")
    step = 1
    lab = lambda: ctx.label(ep_id, "s3", True, step)  # noqa: E731

    em.auth(t0, sa.account, jump, ip, "interactive", label=lab())
    t = t0 + int(rng.integers(30, 120))
    servers = [h for h, v in org.hosts.items() if v.kind == "server" and h not in (jump, target)]
    for dst in rng.choice(servers, size=int(rng.integers(6, 11)), replace=False):
        step += 1
        em.edr(t, jump, "network_connect", sa.account, process="ssh", remote_host=str(dst), label=lab())
        t += int(rng.integers(5, 30))
    step += 1
    em.edr(t, jump, "network_connect", sa.account, process="ssh", remote_host=target, label=lab())
    step += 1
    em.auth(t + 10, sa.account, target, ip, "network", label=lab())
    step += 1
    jewel = runs_as.stores[0]
    em.cloud(t + 60, sa.account, "datastore.read", org.stores[jewel].resource, ip, label=lab())
    return Episode(ep_id, "s3", f"via-{target}", True, (sa.sa_id, jump), t0, t + 60)
