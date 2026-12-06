"""S5: benign look-alikes that must *not* open cases."""

from __future__ import annotations

from constellation.generator.org import DEPARTMENTS, Host, User
from constellation.generator.scenarios import Episode, ScenarioContext
from constellation.geo import (
    ASN_CORP_VPN,
    ASN_CORPORATE,
    REGION_CITIES,
    TRAVEL_CITIES,
    distance_km,
    residential_asn,
)

VARIANTS = ("travel", "corp_vpn", "quarter_end", "new_hire")


def inject(ctx: ScenarioContext, n: int) -> Episode:
    variant = VARIANTS[n % len(VARIANTS)]
    return globals()[f"_{variant}"](ctx, f"s5-{n:03d}")


def _bounds(ctx: ScenarioContext, first_day: int, last_day: int) -> tuple[int, int]:
    return ctx.start_ts + first_day * 86400, ctx.start_ts + (last_day + 1) * 86400


def _travel(ctx: ScenarioContext, ep_id: str) -> Episode:
    """Pre-registered trip: a flight day with no activity, then three days abroad."""
    user = ctx.pick_user()
    dest = max(TRAVEL_CITIES, key=lambda c: (distance_km(user.home_loc, c) > 3000, ctx.rng.random()))
    day = ctx.day(ctx.last_day - 4)
    ctx.behavior.absent.add((user.user_id, day))
    for d in range(day + 1, day + 4):
        ctx.behavior.location_override[(user.user_id, d)] = (dest, residential_asn(dest, 1))
    return Episode(ep_id, "s5", "travel", False, (user.user_id,), *_bounds(ctx, day + 1, day + 4))


def _corp_vpn(ctx: ScenarioContext, ep_id: str) -> Episode:
    """Office login, then a login through the corporate VPN egress in another region."""
    em = ctx.em
    user = ctx.pick_user()
    day = ctx.weekday(ctx.day())
    egress = next(c for r, cs in REGION_CITIES.items() if r != user.region for c in cs)
    t = ctx.work_ts(user, day, 11.0)
    lab = ctx.label(ep_id, "s5", False, 1)
    em.auth(ctx.work_ts(user, day, 8.0), user.account, user.laptop,
            em.geoip.ip_for(ASN_CORPORATE, user.home_loc), label=lab)
    ip = em.geoip.ip_for(ASN_CORP_VPN, egress)
    em.vpn(t, user.account, ip, label=lab)
    em.auth(t + 20, user.account, user.laptop, ip, label=lab)
    return Episode(ep_id, "s5", "corp_vpn", False, (user.user_id,), t, t + 3600)


def _quarter_end(ctx: ScenarioContext, ep_id: str) -> Episode:
    """A finance analyst pulls far more reports than usual for a few hours."""
    rng, em, org = ctx.rng, ctx.em, ctx.org
    user = ctx.pick_user(dept="finance")
    day = ctx.weekday(ctx.day())
    stores = org.dept_stores(user.dept)
    ip = em.geoip.ip_for(ASN_CORPORATE, user.home_loc)
    lab = ctx.label(ep_id, "s5", False, 1)
    start = ctx.work_ts(user, day, 13.0)
    for h in range(3):
        for _ in range(int(rng.integers(8, 16))):
            t = start + h * 3600 + rng.uniform(0, 3600)
            ds = org.stores[stores[int(rng.integers(len(stores)))]]
            em.edr(t, user.laptop, "share_access", user.account, remote_host=ds.host_id,
                   obj=ds.resource, label=lab)
        em.saas(start + h * 3600 + 600, user.account, "docs.example", "download", "q-close.xlsx",
                rng.uniform(15e6, 30e6), ip, label=lab)
    return Episode(ep_id, "s5", "quarter_end", False, (user.user_id,), start, start + 3 * 3600)


def _new_hire(ctx: ScenarioContext, ep_id: str) -> Episode:
    """A new employee with no history ramps up."""
    rng, org = ctx.rng, ctx.org
    idx = 90000 + len(org.users)
    uid, laptop = f"u-{idx:05d}", f"lt-{idx:05d}"
    region = tuple(REGION_CITIES)[int(rng.integers(4))]
    loc = REGION_CITIES[region][0]
    dept = DEPARTMENTS[int(rng.integers(len(DEPARTMENTS)))]
    day = ctx.weekday(ctx.day(ctx.last_day - 2))
    org.hosts[laptop] = Host(laptop, "laptop", 4, "windows")
    org.users[uid] = User(uid, f"user{idx:05d}@cymbal.example", dept, region, loc,
                          residential_asn(loc), f"{dept.title()} Associate", None, laptop,
                          hire_day=day)
    org.member_of.append((uid, f"g-{dept}"))
    ctx.used.add(uid)
    return Episode(ep_id, "s5", "new_hire", False, (uid,), *_bounds(ctx, day, ctx.last_day))
