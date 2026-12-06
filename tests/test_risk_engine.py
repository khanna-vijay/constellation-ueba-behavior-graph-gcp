import pytest

from constellation.features import DAY, HOUR
from constellation.geo import ASN_CORP_VPN, ASN_CORPORATE, CITIES
from constellation.risk_engine import load_weights
from constellation.schema import Geo, NormalizedEvent

T0 = 1_800_000_000


def logon(user, ts, loc, asn, n=[0], etype="user", host="lt-00001"):  # noqa: B006
    n[0] += 1
    c = CITIES[loc]
    return NormalizedEvent(f"e{n[0]}", ts, "auth", "logon", "success", user_id=user, entity_type=etype,
                           dst_host=host, asn=asn, logon_type="interactive",
                           geo=Geo(c.country, c.city, c.lat, c.lon, c.loc_id))


def warm_up(engine, user, loc="jp-tyo", asn=ASN_CORPORATE):
    for i in range(6):
        engine.observe(logon(user, T0 - (10 - i) * DAY, loc, asn), score=False)


def test_weights_match_design_table():
    w = load_weights()
    s = w["signals"]
    assert w["case_threshold"] == 90 and w["half_life_hours"] == 12
    assert (s["impossible_travel"]["base"], s["impossible_travel"]["dampened"]) == (40, 10)
    assert [s[k]["base"] for k in ("new_asn", "new_country", "peer_deviation",
                                   "first_interactive_sa_logon", "crown_jewel_path", "dlp_match",
                                   "upload_trend_21d")] == [15, 25, 30, 45, 30, 25, 35]


def test_impossible_travel_scores_with_reason(engine):
    warm_up(engine, "u-00001")
    engine.observe(logon("u-00001", T0, "jp-tyo", ASN_CORPORATE))
    engine.observe(logon("u-00001", T0 + 40 * 60, "br-sao", 65000))
    cs = {c.signal: c for c in engine.state[("user", "u-00001")].contributions}
    assert cs["impossible_travel"].points == 40
    reason = cs["impossible_travel"].reason
    assert "Tokyo -> Sao Paulo" in reason and "km/h > 900" in reason
    assert cs["new_country"].points == 25 and "new_asn" not in cs


def test_corporate_vpn_egress_dampens_and_skips_novelty(engine):
    warm_up(engine, "u-00002")
    engine.observe(logon("u-00002", T0, "jp-tyo", ASN_CORPORATE))
    engine.observe(logon("u-00002", T0 + 600, "us-nyc", ASN_CORP_VPN))
    cs = engine.state[("user", "u-00002")].contributions
    assert [(c.signal, c.points) for c in cs] == [("impossible_travel", 10)]
    assert "dampened" in cs[0].reason


def test_novelty_rules_wait_for_baseline_maturity(engine):
    engine.observe(logon("u-00003", T0, "jp-tyo", 65001))
    engine.observe(logon("u-00003", T0 + 2 * DAY, "gb-lon", 65002))
    assert engine.state[("user", "u-00003")].contributions == []


def test_first_interactive_service_account_logon_once(engine):
    sa = ("sa", "sa-ci-01")
    engine.observe(logon("sa-ci-01", T0, "us-chi", ASN_CORPORATE, etype="sa", host="jump-01"))
    engine.observe(logon("sa-ci-01", T0 + 3 * HOUR, "us-chi", ASN_CORPORATE, etype="sa", host="jump-02"))
    cs = [c for c in engine.state[sa].contributions if c.signal == "first_interactive_sa_logon"]
    assert len(cs) == 1 and cs[0].points == pytest.approx(45 * 1.2)


def test_novelty_halves_repeats_but_not_escalations(engine):
    e = ("host", "fin-app-01")
    a = engine._add(e, T0, "upload_trend_21d", 35, "dns", "trend", severity=1.0)
    b = engine._add(e, T0 + DAY, "upload_trend_21d", 35, "dns", "trend", severity=1.0)
    c = engine._add(e, T0 + 2 * DAY, "upload_trend_21d", 35, "dns", "trend", severity=1.5)
    assert (a.points, b.points) == (56.0, 28.0)
    assert c.points == pytest.approx(35 * 1.5 * 1.6)
    assert engine._add(e, T0 + 2 * DAY + 60, "upload_trend_21d", 35, "dns", "trend") is None


def test_decay_and_window(engine):
    e = ("user", "u-00004")
    engine._add(e, T0, "dlp_match", 25, "f", "dlp")
    assert engine.risk(e, T0) == pytest.approx(25)
    assert engine.risk(e, T0 + 12 * HOUR) == pytest.approx(12.5)
    assert engine.risk(e, T0 + 25 * HOUR) == 0


def test_risk_takes_strongest_per_signal_type(engine):
    e = ("user", "u-00005")
    engine._add(e, T0, "dlp_match", 25, "a", "dlp a")
    engine._add(e, T0, "dlp_match", 25, "b", "dlp b", severity=4 / 3)
    engine._add(e, T0, "new_asn", 15, "64999", "asn")
    assert engine.risk(e, T0) == pytest.approx(25 * 4 / 3 + 15, abs=0.1)


def test_multipliers(engine, org):
    assert engine.asset_multiplier(("host", "db-01")) == 1.6
    assert engine.asset_multiplier(("host", "lt-00001")) == 1.0
    assert engine.asset_multiplier(("sa", "sa-etl-01")) == 1.2
    org.hr_changes.append((T0, "u-00006", "resignation_submitted"))
    from constellation.features import FeatureStore
    from constellation.graph import graph_from_org
    from constellation.risk_engine import RiskEngine
    eng = RiskEngine(org, FeatureStore(), graph_from_org(org))
    assert eng.hr_multiplier(("user", "u-00006"), T0 - 1) == 1.0
    assert eng.hr_multiplier(("user", "u-00006"), T0 + 1) == 1.5


def test_case_opens_at_threshold_with_traceable_points(engine):
    e = ("user", "u-00007")
    engine._add(e, T0, "impossible_travel", 40, "a->b", "travel")
    engine._add(e, T0, "new_country", 25, "BR", "country")
    engine._maybe_open(e, T0)
    assert engine.cases == []
    engine._add(e, T0 + 60, "peer_deviation", 30, "share_accesses", "peer")
    engine._maybe_open(e, T0 + 60)
    [case] = engine.cases
    assert case.risk_score >= 90 and case.scenario_guess == "credential_compromise"
    assert all(c.reason.startswith(f"+{c.points:g} ") for c in case.contributions)
    engine._add(e, T0 + 120, "dlp_match", 25, "x", "dlp")
    assert len(engine.cases) == 1 and case.contributions[-1].signal == "dlp_match"
