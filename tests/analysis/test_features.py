import math
import random

from keysdetc.common.features import (MIN_FOR_IQR, MIN_FOR_MEDIAN, N_FEATURES, PAUSE_MS,
                                      extract, feature_names, windows)
from keysdetc.common.zones import Zone

MS = 1_000_000


def rec(a, b, dwell_ms, dd_ms):
    return [int(a), int(b), int(dwell_ms * MS), int(dd_ms * MS)]


def val(vector, name):
    return vector[feature_names().index(name)]


def test_vector_length_and_unique_names():
    names = feature_names()
    assert len(names) == N_FEATURES == len(set(names))
    assert len(extract([])) == N_FEATURES


def test_order_of_records_never_changes_the_vector():
    """The privacy design rests on this: shuffling the bag must cost no accuracy.

    If this ever fails, the shuffled format is losing information that ordered
    data would keep, and the whole trade-off in the paper has to be re-argued.
    """
    rng = random.Random(4)
    records = [rec(rng.randrange(15), rng.randrange(15), rng.uniform(50, 140),
                   rng.uniform(80, 400)) for _ in range(300)]
    base = extract(records)
    for seed in range(5):
        shuffled = records[:]
        random.Random(seed).shuffle(shuffled)
        got = extract(shuffled)
        for i, (a, b) in enumerate(zip(base, got)):
            assert (math.isnan(a) and math.isnan(b)) or a == b, feature_names()[i]


def test_medians_and_iqr_are_the_values_we_claim():
    # five identical-zone records with known dwells: 10, 20, 30, 40, 50 ms
    records = [rec(Zone.L_HOME, Zone.R_HOME, d, 200) for d in (10, 20, 30, 40, 50)]
    v = extract(records)
    assert val(v, "dwell_med.L_HOME") == 30.0
    # inclusive quartiles of 10..50 are 20 and 40
    assert val(v, "dwell_iqr.L_HOME") == 20.0
    assert val(v, "all_dd_med") == 200.0
    assert val(v, "zone_share.L_HOME") == 1.0
    assert val(v, "zone_share.R_HOME") == 0.0


def test_too_few_samples_give_nan_not_a_guess():
    two = [rec(Zone.L_TOP, Zone.L_TOP, 50, 100)] * (MIN_FOR_MEDIAN - 1)
    assert math.isnan(val(extract(two), "dwell_med.L_TOP"))

    enough_for_median = [rec(Zone.L_TOP, Zone.L_TOP, 50, 100)] * MIN_FOR_MEDIAN
    v = extract(enough_for_median)
    assert val(v, "dwell_med.L_TOP") == 50.0
    assert math.isnan(val(v, "dwell_iqr.L_TOP")), "IQR needs more samples than a median"

    enough_for_iqr = [rec(Zone.L_TOP, Zone.L_TOP, 50, 100)] * MIN_FOR_IQR
    assert val(extract(enough_for_iqr), "dwell_iqr.L_TOP") == 0.0


def test_unseen_zones_and_pairs_are_nan():
    v = extract([rec(Zone.L_HOME, Zone.L_HOME, 50, 100)] * 6)
    assert math.isnan(val(v, "dwell_med.R_BOTTOM"))
    assert math.isnan(val(v, "pair_med.R_TOP>R_HOME"))
    assert val(v, "pair_med.L_HOME>L_HOME") == 100.0


def test_overlap_and_pause_rates():
    # ud = dd - dwell; negative means the next key went down before this one came up
    overlapping = [rec(Zone.L_TOP, Zone.R_TOP, 120, 70)] * 4
    normal = [rec(Zone.L_TOP, Zone.R_TOP, 60, 150)] * 4
    v = extract(overlapping + normal)
    assert val(v, "overlap_rate") == 0.5
    # ud values are -50 four times and 90 four times; the median sits between them
    assert val(v, "all_ud_med") == 20.0
    assert val(v, "pause_rate") == 0.0

    v2 = extract(normal + [rec(Zone.L_TOP, Zone.R_TOP, 60, PAUSE_MS + 1)] * 4)
    assert val(v2, "pause_rate") == 0.5


def test_transition_classes_select_the_right_records():
    left_to_right = [rec(Zone.L_HOME, Zone.R_HOME, 50, 100)] * 5
    right_to_left = [rec(Zone.R_HOME, Zone.L_HOME, 50, 300)] * 5
    v = extract(left_to_right + right_to_left)
    assert val(v, "dd_med.LR") == 100.0
    assert val(v, "dd_med.RL") == 300.0
    assert math.isnan(val(v, "dd_med.LL"))
    assert math.isnan(val(v, "dd_med.SAME_ZONE"))


def test_shift_digit_and_backspace_classes():
    v = extract([rec(Zone.SHIFT_L, Zone.L_TOP, 180, 90)] * 5
                + [rec(Zone.L_HOME, Zone.BACKSPACE_DELETE, 50, 250)] * 5
                + [rec(Zone.DIGIT_TOP, Zone.DIGIT_TOP, 60, 160)] * 5)
    assert val(v, "dd_med.SHIFT") == 90.0
    assert val(v, "dd_med.TO_BACKSPACE") == 250.0
    assert val(v, "dd_med.DIGIT") == 160.0
    assert math.isclose(val(v, "zone_share.BACKSPACE_DELETE"), 0.0)   # counted as zone_a only
    assert math.isclose(val(v, "zone_share.SHIFT_L"), 1 / 3)


def test_features_md_describes_the_real_vector():
    """Documentation that drifts is worse than none, so pin the numbers it quotes."""
    from pathlib import Path

    from keysdetc.common.features import FEATURE_VERSION, N_CONDITIONAL

    doc = (Path(__file__).parents[2] / "docs" / "FEATURES.md").read_text(encoding="utf-8")
    assert f"version `{FEATURE_VERSION}`" in doc
    assert f"{N_FEATURES} features" in doc
    assert f"0–{N_CONDITIONAL - 1}" in doc, "the conditional range in the doc is stale"
    # the block boundaries quoted in the index column
    names = feature_names()
    for idx, name in [(0, "dwell_med.L_TOP"), (15, "dwell_iqr.L_TOP"), (30, "dd_med.LL"),
                      (42, "dd_iqr.LL"), (54, "pair_med.L_TOP>L_TOP"),
                      (103, "all_dwell_med"), (110, "zone_share.L_TOP")]:
        assert names[idx] == name, f"block boundaries moved: index {idx} is {names[idx]}"


def test_windows_chops_evenly_and_drops_the_tail():
    records = [rec(0, 1, 50, 100) for _ in range(250)]
    ws = windows(records, 100)
    assert [len(w) for w in ws] == [100, 100]        # the last 50 are dropped
    assert windows(records[:99], 100) == []
    assert len(windows(records, 50)) == 5
