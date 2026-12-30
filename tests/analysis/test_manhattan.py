import math
import random

from keysdetc.common.features import N_FEATURES, extract
from keysdetc.common.manhattan import (MIN_SCORED_CONDITIONAL, ManhattanModel, equal_error_rate)
from keysdetc.common.zones import Zone

MS = 1_000_000


def typist(seed, dwell_mu, flight_mu, n_windows=25, n_records=120):
    """Windows from a synthetic person with a characteristic rhythm."""
    rng = random.Random(seed)
    out = []
    for _ in range(n_windows):
        records = []
        for _ in range(n_records):
            a, b = rng.randrange(7), rng.randrange(7)
            records.append([a, b,
                            int(max(10, rng.gauss(dwell_mu, 12)) * MS),
                            int(max(20, rng.gauss(flight_mu, 30)) * MS)])
        out.append(extract(records))
    return out


def test_a_users_own_windows_score_lower_than_a_strangers():
    owner = typist(1, dwell_mu=95, flight_mu=170)
    model = ManhattanModel.train(owner[:15])
    own = [model.score(v) for v in owner[15:]]
    stranger = [model.score(v) for v in typist(2, dwell_mu=62, flight_mu=105)]
    assert all(s is not None for s in own + stranger)
    assert max(own) < min(stranger), "the two people are not separated at all"


def test_training_on_a_person_then_scoring_them_gives_a_small_number():
    vs = typist(3, dwell_mu=90, flight_mu=160)
    model = ManhattanModel.train(vs)
    # Average deviation of the training data itself is ~1 MAD by construction.
    scores = [model.score(v) for v in vs]
    assert 0.3 < sum(scores) / len(scores) < 2.0


def test_constant_and_rare_features_are_not_used():
    vectors = [[1.0] * N_FEATURES for _ in range(10)]        # every feature constant
    model = ManhattanModel.train(vectors)
    assert model.n_usable == 0, "a feature that never varies cannot be evidence"
    assert model.score([1.0] * N_FEATURES) is None

    too_few = [[float(i)] * N_FEATURES for i in range(3)]    # below MIN_TRAIN_SAMPLES
    assert ManhattanModel.train(too_few).n_usable == 0


def test_a_window_too_sparse_to_judge_returns_none():
    model = ManhattanModel.train(typist(4, dwell_mu=90, flight_mu=160))
    assert model.n_usable > MIN_SCORED_CONDITIONAL
    # One zone pair only. The global stats and zone shares are still present, so
    # this is exactly the case that a naive "count non-NaN features" check misses.
    sparse = extract([[int(Zone.L_HOME), int(Zone.L_HOME), 80 * MS, 150 * MS]] * 6)
    assert model.score(sparse) is None, "a near-empty window must not produce a confident score"
    assert model.score(extract([])) is None


def test_model_survives_a_round_trip():
    model = ManhattanModel.train(typist(5, dwell_mu=88, flight_mu=150))
    v = typist(6, dwell_mu=70, flight_mu=120)[0]
    back = ManhattanModel.from_dict(model.to_dict())
    assert back.n_usable == model.n_usable
    assert back.score(v) == model.score(v)


def test_equal_error_rate_at_the_extremes():
    eer, _ = equal_error_rate([0.0, 0.1, 0.2], [5.0, 6.0, 7.0])
    assert eer == 0.0, "perfectly separated scores must give 0%"

    same = [1.0, 2.0, 3.0, 4.0]
    eer, _ = equal_error_rate(same, same)
    assert 0.4 <= eer <= 0.6, "identical distributions must give about 50%"

    assert math.isnan(equal_error_rate([], [1.0])[0])
    assert math.isnan(equal_error_rate([1.0], [])[0])


def test_equal_error_rate_threshold_actually_separates():
    genuine = [0.5, 0.8, 1.0, 1.2]
    impostor = [2.0, 2.5, 3.0, 4.0]
    eer, thr = equal_error_rate(genuine, impostor)
    assert eer == 0.0
    assert max(genuine) <= thr < min(impostor)
