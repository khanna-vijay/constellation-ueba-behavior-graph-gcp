import numpy as np
import pytest

from constellation.features import FINGERPRINT, FeatureStore
from constellation.peers import PeerModel, davies_bouldin, kmeans, standardize, sweep
from constellation.schema import NormalizedEvent

H = 3600


def ev(ts, activity="share_access", user="u-1", dst="fs-a", src="lt-1", nbytes=0):
    return NormalizedEvent(f"{ts}-{dst}-{activity}", ts, "edr", activity, "success", user_id=user,
                           entity_type="user", src_host=src, dst_host=dst, bytes_out=nbytes)


def test_rollups_mirror_hourly_and_daily_cmv():
    fs = FeatureStore()
    for i, dst in enumerate(["fs-a", "fs-b", "fs-a"]):
        fs.add(ev(10 * H + i, dst=dst))
    fs.add(ev(11 * H, activity="dns_query", nbytes=500))
    row = fs.current_hour(("user", "u-1"), 10 * H + 59)
    assert (row.events, row.share_accesses, row.distinct_hosts) == (3, 3, 2)
    assert fs.current_hour(("host", "lt-1"), 10 * H).events == 3     # host row too
    day = fs.daily[("user", "u-1")][0]
    assert day.events == 4 and day.dns_bytes == 500


def test_daily_series_is_dense():
    fs = FeatureStore()
    fs.add(ev(86400 * 2 + 5, activity="dns_query", nbytes=100))
    series = fs.daily_series(("host", "lt-1"), "dns_bytes", 0, 86400 * 4)
    assert series.tolist() == [0, 0, 100, 0]


def test_fingerprint_has_twelve_features():
    fs = FeatureStore()
    assert fs.fingerprint(("user", "u-1"), 0, 10 * H) is None
    for h in range(6):
        fs.add(ev(h * H, dst=f"fs-{h % 3}"))
    fp = fs.fingerprint(("user", "u-1"), 0, 10 * H)
    assert fp.shape == (len(FINGERPRINT),) == (12,)
    assert fp[FINGERPRINT.index("distinct_hosts")] == 3


def _blobs(seed=0):
    rng = np.random.default_rng(seed)
    centers = np.array([[0, 0], [10, 10], [0, 10]])
    return np.vstack([c + rng.normal(0, 0.5, (30, 2)) for c in centers]), np.repeat([0, 1, 2], 30)


def test_kmeans_recovers_separated_clusters():
    x, truth = _blobs()
    labels, _ = kmeans(x, 3, np.random.default_rng(1))
    for t in range(3):
        assert len(set(labels[truth == t])) == 1
    with pytest.raises(ValueError):
        kmeans(x, 0, np.random.default_rng(0))


def test_sweep_picks_k_by_davies_bouldin():
    x, _ = _blobs()
    k, labels, scores = sweep(x, [2, 3, 5, 8])
    assert k == 3 and scores[3] == min(scores.values())
    xs = standardize(x)
    l2, c2 = kmeans(xs, 2, np.random.default_rng(0))
    assert davies_bouldin(xs, labels, np.array([xs[labels == j].mean(0) for j in range(3)])) < \
        davies_bouldin(xs, l2, c2)


def test_online_peer_deviation_uses_cluster_hour_stats():
    model = PeerModel(2, {("user", "u-1"): 1})
    model.stats[(1, 8)] = {"events": (5, 3), "share_accesses": (3, 2),
                           "bytes_out": (1e6, 5e6), "distinct_hosts": (1, 1.5)}
    row = {"events": 50, "share_accesses": 41, "bytes_out": 1e6, "distinct_hosts": 2}
    devs = model.deviations(("user", "u-1"), row, 8 * H)
    assert devs[0].feature == "share_accesses" and devs[0].z == pytest.approx(19.0)
    assert {d.feature for d in devs} == {"share_accesses", "events"}
    assert model.deviations(("user", "u-1"), row, 8 * H, min_delta={"events": 100})[0].feature \
        == "share_accesses"
    assert model.deviations(("user", "u-9"), row, 8 * H) == []


def test_fitted_peers_separate_service_accounts_from_users(result):
    peers = result.peers
    sa_clusters = {c for (t, _), c in peers.assignment.items() if t == "sa" and _.startswith("sa-ci")}
    user_clusters = [c for (t, _), c in peers.assignment.items() if t == "user"]
    assert peers.k >= 2 and sa_clusters
    assert sum(c in sa_clusters for c in user_clusters) <= len(user_clusters) * 0.1
