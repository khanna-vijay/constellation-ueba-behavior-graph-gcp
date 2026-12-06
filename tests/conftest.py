from __future__ import annotations

import numpy as np
import pytest

from constellation.features import FeatureStore
from constellation.generator import GeneratorConfig, generate
from constellation.generator.org import build_org
from constellation.graph import graph_from_org
from constellation.pipeline import run_pipeline
from constellation.risk_engine import RiskEngine

SMALL = GeneratorConfig(seed=3, n_users=36, days=18, training_days=8, episodes_per_class=2)


@pytest.fixture(scope="session")
def dataset():
    return generate(SMALL)


@pytest.fixture(scope="session")
def result(dataset):
    return run_pipeline(dataset)


@pytest.fixture
def org():
    return build_org(np.random.default_rng(0), 24)


@pytest.fixture
def engine(org):
    return RiskEngine(org, FeatureStore(), graph_from_org(org), latency_s=0)
