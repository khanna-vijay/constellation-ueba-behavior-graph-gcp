"""S1: compromised credentials + impossible travel, then file-share enumeration."""

from __future__ import annotations

from constellation.generator.scenarios import Episode, ScenarioContext
from constellation.geo import ASN_CORPORATE, ATTACK_CITIES, distance_km, residential_asn


def inject(ctx: ScenarioContext, n: int) -> Episode:
    rng, em, org = ctx.rng, ctx.em, ctx.org
    ep_id = f"s1-{n:03d}"
    user = ctx.pick_user(region=("JP", "US", "DE", "SA")[n % 4])
    day = ctx.weekday(ctx.day(ctx.last_day - 1))
    legit_ts = ctx.work_ts(user, day, rng.uniform(9.0, 15.0))
    gap_s = int(rng.uniform(30, 60) * 60)
    t0 = legit_ts + gap_s
    city = max(ATTACK_CITIES, key=lambda c: (distance_km(user.home_loc, c), rng.random()))
    benign, step = ctx.label(ep_id, "s1", False, 0), 1

    em.auth(legit_ts, user.account, user.laptop, em.geoip.ip_for(ASN_CORPORATE, user.home_loc),
            label=benign)
    attacker_ip = em.geoip.ip_for(residential_asn(city, 1), city)
    em.auth(t0, user.account, "vdi-01", attacker_ip, label=ctx.label(ep_id, "s1", True, step))

    # Enumerate shares on file servers the victim has never touched.
    servers = [h for h in org.hosts if h.startswith("fs-") and h != f"fs-{user.dept}"]
    targets = list(rng.choice(servers, size=int(rng.integers(5, 10)), replace=False))
    if "fs-finance" not in targets and user.dept != "finance":
        targets[0] = "fs-finance"
    stores = [d for d in org.stores.values() if d.host_id in targets]
    t = t0 + int(rng.integers(20, 60))
    for _ in range(int(rng.integers(25, 60))):
        step += 1
        ds = stores[int(rng.integers(len(stores)))]
        em.edr(t, "vdi-01", "share_access", user.account, remote_host=ds.host_id, obj=ds.resource,
               label=ctx.label(ep_id, "s1", True, step))
        t += int(rng.integers(5, 25))
    return Episode(ep_id, "s1", f"from-{city}", True, (user.user_id,), t0, t)
