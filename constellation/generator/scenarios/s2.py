"""S2: insider exfiltration before resignation."""

from __future__ import annotations

from constellation.generator.scenarios import Episode, ScenarioContext


def inject(ctx: ScenarioContext, n: int) -> Episode:
    rng, em, org = ctx.rng, ctx.em, ctx.org
    ep_id = f"s2-{n:03d}"
    user = ctx.pick_user(dept=("sales", "engineering", "finance", "marketing")[n % 4])
    day0 = ctx.weekday(ctx.day(ctx.last_day - 3))
    org.hr_changes.append((ctx.work_ts(user, day0, 8.0), user.user_id, "resignation_submitted"))
    ip = em.geoip.ip_for(user.home_asn, user.home_loc)
    ramp_days = int(rng.integers(2, 4))
    step, first, last = 0, None, 0
    for k in range(ramp_days):
        day = min(day0 + k, ctx.last_day)
        for _ in range(4 + 4 * k):
            step += 1
            t = ctx.work_ts(user, day, rng.uniform(9.5, 16.5))
            em.saas(t, user.account, "crm.example", "download", f"accounts-export-{step}.csv",
                    rng.lognormal(15.5 + 0.4 * k, 0.3), ip, label=ctx.label(ep_id, "s2", True, step))
            first, last = min(first or t, t), max(last, t)
    day = min(day0 + ramp_days, ctx.last_day)
    t = ctx.work_ts(user, day, rng.uniform(10, 15))
    for i in range(int(rng.integers(3, 7))):
        step += 1
        size = rng.uniform(40e6, 150e6)
        em.saas(t, user.account, "personalcloud.example", "upload", f"archive-{i}.zip", size, ip,
                label=ctx.label(ep_id, "s2", True, step))
        if i < 2:
            em.dlp(t + 5, user.account, "web_upload", "personalcloud.example", f"archive-{i}.zip",
                   int(rng.integers(3, 5)), label=ctx.label(ep_id, "s2", True, step))
        t += int(rng.integers(60, 600))
    return Episode(ep_id, "s2", f"ramp-{ramp_days}d", True, (user.user_id,), int(first), int(t))
