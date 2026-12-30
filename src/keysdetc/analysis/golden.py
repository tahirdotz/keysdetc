"""Build the golden feature file.

The file pins the feature computation: it stores input records next to the
vector they must produce. If a refactor changes any number, the test fails and
whoever made the change has to decide whether it was intended and bump
FEATURE_VERSION. Without this, models trained last month quietly stop matching
features computed today.

The file is self-contained: the test reads records straight out of it, so it
does not depend on the simulated typist staying unchanged.
"""
from __future__ import annotations

import math
import random

from ..agent.pipeline import KeystrokeProcessor
from ..common.digraph import digraphs
from ..common.features import FEATURE_VERSION, extract, feature_names
from ..common.zones import Zone
from ..sim.typist import FakeProvider, feed, type_text

_TEXT = ("The quarterly report is attached, kindly review the figures in section 4. "
         "Please check the balance of the account and send me the statement today.")
_EDITS = ("select id, name, amount from transactions where branch = 12; "
          "oops\b\b\b\b fixed. Amount = 45,900 TK (approved).")


def _records(text: str, seed: int, *, dwell=(95.0, 20.0), flight=(150.0, 45.0)) -> list[list[int]]:
    """Text -> digraph records through the real pipeline, deterministically."""
    bursts: list = []
    proc = KeystrokeProcessor(FakeProvider("office"), bursts.append, epoch_offset_ns=0)
    feed(proc, type_text(text, rng=random.Random(seed), dwell_ms=dwell, flight_ms=flight))
    out: list[list[int]] = []
    for b in bursts:
        out += digraphs(b.events)
    return out


def _hand(pairs: list[tuple[int, int, int, int]]) -> list[list[int]]:
    return [list(p) for p in pairs]


def build_golden() -> dict:
    ms = 1_000_000
    cases = [
        ("english_office", _records(_TEXT, seed=11)),
        ("fast_typist", _records(_TEXT, seed=11, dwell=(62.0, 11.0), flight=(95.0, 22.0))),
        ("with_edits_and_digits", _records(_EDITS, seed=7)),
        # Boundary cases for the MIN_FOR_* rules and the division guards.
        ("six_records", _records(_TEXT, seed=11)[:6]),
        ("two_records", _records(_TEXT, seed=11)[:2]),
        ("empty", []),
        ("single_zone_pair", _hand([(int(Zone.L_HOME), int(Zone.L_HOME), 80 * ms, 150 * ms)] * 8)),
        ("overlapping_keys", _hand([(int(Zone.L_TOP), int(Zone.R_TOP), 120 * ms, 70 * ms)] * 6)),
    ]
    return {
        "feature_version": FEATURE_VERSION,
        "names": feature_names(),
        "note": "null means NaN: the statistic had too few samples to measure.",
        "cases": [
            {"name": name,
             "records": recs,
             "vector": [None if math.isnan(v) else v for v in extract(recs)]}
            for name, recs in cases
        ],
    }
