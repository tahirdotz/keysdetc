"""Digraph records -> one fixed-length feature vector.

Shared by the server (scoring) and the analysis tools (training, evaluation), so
it uses the standard library only: the same input must give bit-identical output
everywhere, and tests/analysis/test_features_golden.py pins that.

The layout is frozen per FEATURE_VERSION. Adding, removing or reordering a
feature means bumping the version, because stored vectors and trained models
from an older version become meaningless. See docs/FEATURES.md.

Every statistic is NaN when there is too little data to measure it honestly; the
detector skips those rather than inventing a value.
"""
from __future__ import annotations

import math
from statistics import median, quantiles
from typing import Iterable, Sequence

from .zones import N_ZONES, Zone

FEATURE_VERSION = "v1"

NS_PER_MS = 1_000_000.0

# Measurement rules. A median needs fewer samples to be meaningful than a spread.
MIN_FOR_MEDIAN = 3
MIN_FOR_IQR = 5
PAUSE_MS = 500.0          # a gap this long counts as "thinking", not typing

_LEFT = frozenset({Zone.L_TOP, Zone.L_HOME, Zone.L_BOTTOM})
_RIGHT = frozenset({Zone.R_TOP, Zone.R_HOME, Zone.R_BOTTOM})
_SHIFT = frozenset({Zone.SHIFT_L, Zone.SHIFT_R})
_DIGIT = frozenset({Zone.DIGIT_TOP, Zone.DIGIT_NUMPAD})

# Zone pairs reported individually. Restricted to the six letter zones plus
# space: every other pair is too rare to measure inside one window.
LETTER7 = (Zone.L_TOP, Zone.L_HOME, Zone.L_BOTTOM,
           Zone.R_TOP, Zone.R_HOME, Zone.R_BOTTOM, Zone.SPACE)

# Transition classes. They deliberately overlap (SAME_ZONE also falls in LL or
# RR): each one is a separate view of the same records, not a partition.
TRANSITIONS: tuple[tuple[str, object], ...] = (
    ("LL",             lambda a, b: a in _LEFT and b in _LEFT),
    ("RR",             lambda a, b: a in _RIGHT and b in _RIGHT),
    ("LR",             lambda a, b: a in _LEFT and b in _RIGHT),
    ("RL",             lambda a, b: a in _RIGHT and b in _LEFT),
    ("SAME_ZONE",      lambda a, b: a == b),
    ("TO_SPACE",       lambda a, b: b == Zone.SPACE),
    ("FROM_SPACE",     lambda a, b: a == Zone.SPACE),
    ("TO_BACKSPACE",   lambda a, b: b == Zone.BACKSPACE_DELETE),
    ("FROM_BACKSPACE", lambda a, b: a == Zone.BACKSPACE_DELETE),
    ("SHIFT",          lambda a, b: a in _SHIFT or b in _SHIFT),
    ("DIGIT",          lambda a, b: a in _DIGIT or b in _DIGIT),
    ("PUNCT",          lambda a, b: a == Zone.PUNCT_OTHER or b == Zone.PUNCT_OTHER),
)

GLOBAL_NAMES = ("all_dwell_med", "all_dwell_iqr", "all_dd_med", "all_dd_iqr",
                "all_ud_med", "overlap_rate", "pause_rate")


def feature_names() -> list[str]:
    """Names in vector order. Index i of a vector is feature_names()[i]."""
    names = [f"dwell_med.{z.name}" for z in Zone]
    names += [f"dwell_iqr.{z.name}" for z in Zone]
    names += [f"dd_med.{t}" for t, _ in TRANSITIONS]
    names += [f"dd_iqr.{t}" for t, _ in TRANSITIONS]
    names += [f"pair_med.{a.name}>{b.name}" for a in LETTER7 for b in LETTER7]
    names += list(GLOBAL_NAMES)
    names += [f"zone_share.{z.name}" for z in Zone]
    return names


N_FEATURES = len(feature_names())

# Features 0..N_CONDITIONAL-1 exist only if the window actually touched that zone,
# transition class or pair; the rest (global stats, zone shares) are produced for
# any non-empty window. Only the conditional ones say whether a window is rich
# enough to judge, which is why the detector counts them separately.
N_CONDITIONAL = 2 * N_ZONES + 2 * len(TRANSITIONS) + len(LETTER7) ** 2


def _med(xs: Sequence[float]) -> float:
    return median(xs) if len(xs) >= MIN_FOR_MEDIAN else math.nan


def _iqr(xs: Sequence[float]) -> float:
    if len(xs) < MIN_FOR_IQR:
        return math.nan
    q1, _q2, q3 = quantiles(xs, n=4, method="inclusive")
    return q3 - q1


def extract(records: Iterable[Sequence[int]]) -> list[float]:
    """[(zone_a, zone_b, dwell_a_ns, dd_ns), ...] -> N_FEATURES floats (ms units).

    Records may be in any order: nothing here depends on their sequence, which is
    why the shuffled "bag" format loses no feature. Unmeasurable entries are NaN.
    """
    dwell_by_zone: list[list[float]] = [[] for _ in range(N_ZONES)]
    dd_by_trans: list[list[float]] = [[] for _ in TRANSITIONS]
    dd_by_pair: dict[tuple[int, int], list[float]] = {}
    all_dwell: list[float] = []
    all_dd: list[float] = []
    all_ud: list[float] = []
    zone_count = [0] * N_ZONES
    n_overlap = n_pause = n = 0

    for rec in records:
        za, zb, dwell_ns, dd_ns = rec[0], rec[1], rec[2], rec[3]
        dwell = dwell_ns / NS_PER_MS
        dd = dd_ns / NS_PER_MS
        ud = dd - dwell                      # flight time; negative = keys overlap
        n += 1
        if 0 <= za < N_ZONES:
            dwell_by_zone[za].append(dwell)
            zone_count[za] += 1
        all_dwell.append(dwell)
        all_dd.append(dd)
        all_ud.append(ud)
        if ud < 0:
            n_overlap += 1
        if dd > PAUSE_MS:
            n_pause += 1
        for i, (_name, pred) in enumerate(TRANSITIONS):
            if pred(za, zb):
                dd_by_trans[i].append(dd)
        if za in LETTER7 and zb in LETTER7:
            dd_by_pair.setdefault((za, zb), []).append(dd)

    out: list[float] = []
    out += [_med(dwell_by_zone[z]) for z in range(N_ZONES)]
    out += [_iqr(dwell_by_zone[z]) for z in range(N_ZONES)]
    out += [_med(v) for v in dd_by_trans]
    out += [_iqr(v) for v in dd_by_trans]
    out += [_med(dd_by_pair.get((a, b), ())) for a in LETTER7 for b in LETTER7]
    out += [
        _med(all_dwell), _iqr(all_dwell), _med(all_dd), _iqr(all_dd), _med(all_ud),
        (n_overlap / n) if n else math.nan,
        (n_pause / n) if n else math.nan,
    ]
    out += [(zone_count[z] / n) if n else math.nan for z in range(N_ZONES)]

    assert len(out) == N_FEATURES, f"{len(out)} != {N_FEATURES}"
    return out


def windows(records: Sequence[Sequence[int]], n: int) -> list[Sequence[Sequence[int]]]:
    """Chop records into consecutive windows of exactly n. A short tail is dropped,
    so every window carries the same amount of evidence."""
    if n <= 0:
        raise ValueError("window size must be positive")
    return [records[i:i + n] for i in range(0, len(records) - n + 1, n)]
