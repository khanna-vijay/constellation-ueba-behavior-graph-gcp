import math

import pytest

from constellation.eval.metrics import bootstrap_median, fmt_ci, wilson
from constellation.eval.score import matches, score
from constellation.risk_engine import load_weights
from tests.conftest import SMALL


def _scorecard(result, dataset):
    return score(result.cases, dataset.episodes, len(result.features.entities()),
                 SMALL.days - SMALL.training_days)


def test_wilson_interval_matches_design_example():
    p, lo, hi = wilson(47, 50)
    assert p == 0.94 and lo == pytest.approx(0.838, abs=0.005) and hi == pytest.approx(0.979, abs=0.005)
    assert math.isnan(wilson(0, 0)[0]) and wilson(0, 10)[1] == 0.0
    assert fmt_ci((0.5, 0.25, 0.75)) == "0.50 [0.25, 0.75]"


def test_bootstrap_median_interval_brackets_median():
    med, lo, hi = bootstrap_median([10, 20, 30, 40, 50, 60, 70], seed=1)
    assert med == 40 and lo <= med <= hi
    assert math.isnan(bootstrap_median([])[0])


def test_attack_scenarios_are_detected(result, dataset):
    sc = _scorecard(result, dataset)
    assert sc.overall_recall()[0] >= 0.75
    assert sc.s5_false[0] == 0
    assert sc.precision[0] >= 0.8


def test_s1_mttd_under_two_minutes(result, dataset):
    sc = _scorecard(result, dataset)
    assert sc.mttd_s["s1"][0] < 120


def test_every_point_traces_to_a_configured_signal(result):
    signals = set(load_weights()["signals"])
    assert result.cases
    for case in result.cases:
        assert case.risk_score >= 90
        for c in case.contributions:
            assert c.signal in signals and c.reason.startswith("+") and c.points > 0


def test_case_matching_window(result, dataset):
    case = result.cases[0]
    ep = next(e for e in dataset.episodes if matches(case, e))
    assert case.entity[1] in ep.entities and case.opened_at >= ep.start


def test_benign_lookalikes_stay_below_threshold(result, dataset):
    for ep in (e for e in dataset.episodes if e.scenario == "s5"):
        key = next(k for k in result.engine.state if k[1] == ep.entities[0]) \
            if any(k[1] == ep.entities[0] for k in result.engine.state) else None
        if key:
            peak = max((result.engine.risk(key, c.ts) for c in result.engine.state[key].contributions),
                       default=0)
            assert peak < 90


def test_scorecard_renders(result, dataset):
    text = _scorecard(result, dataset).render()
    for needle in ("S1 credential compromise", "case precision", "S5 false cases", "per 1,000 entity-days"):
        assert needle in text
