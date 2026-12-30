"""The golden file pins the feature computation.

If this fails, a change altered the numbers. Decide whether that was intended:
if it was, bump FEATURE_VERSION in common/features.py and regenerate with
  keysdetc-analyze golden tests/analysis/golden_features.json
Regenerating to make a red test go green, without bumping the version, silently
breaks every model trained before the change.
"""
import json
import math
from pathlib import Path

import pytest

from keysdetc.common.features import FEATURE_VERSION, N_FEATURES, extract, feature_names

GOLDEN = Path(__file__).with_name("golden_features.json")


@pytest.fixture(scope="module")
def golden():
    return json.loads(GOLDEN.read_text())


def test_version_and_names_match(golden):
    assert golden["feature_version"] == FEATURE_VERSION, (
        "the golden file was built by a different feature version")
    assert golden["names"] == feature_names()
    assert len(golden["names"]) == N_FEATURES


def test_every_case_reproduces_exactly(golden):
    for case in golden["cases"]:
        got = extract(case["records"])
        want = case["vector"]
        assert len(got) == N_FEATURES
        for i, (g, w) in enumerate(zip(got, want)):
            name = golden["names"][i]
            if w is None:
                assert math.isnan(g), f"{case['name']}/{name}: expected NaN, got {g}"
            else:
                assert not math.isnan(g), f"{case['name']}/{name}: expected {w}, got NaN"
                assert math.isclose(g, w, rel_tol=1e-9, abs_tol=1e-12), \
                    f"{case['name']}/{name}: expected {w}, got {g}"


def test_golden_covers_the_boundaries(golden):
    """The file is only useful if it exercises the rules, not just happy paths."""
    names = {c["name"] for c in golden["cases"]}
    assert {"empty", "two_records", "six_records"} <= names
    by_name = {c["name"]: c for c in golden["cases"]}
    assert by_name["empty"]["records"] == []
    assert all(v is None for v in by_name["empty"]["vector"]), \
        "with no records every feature must be NaN, including the rates"
    # A real typing sample must actually measure most things, or the file proves little.
    real = by_name["english_office"]["vector"]
    assert sum(v is not None for v in real) > N_FEATURES // 2
