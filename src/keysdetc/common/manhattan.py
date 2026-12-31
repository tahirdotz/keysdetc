"""Scaled Manhattan detector: the phase-3 baseline.

This is the strongest of the simple detectors in Killourhy & Maxion (DSN 2009),
and it is here to be beaten, not shipped: phase 4 adds the per-user classifier.
Keeping a published baseline in the repo means every later improvement can be
stated as "better than this, measured the same way".

The score is the average number of mean-absolute-deviations a window sits from
the user's enrolment profile. Low = looks like the owner, high = does not.
Features missing from the window, or never measurable during enrolment, are
skipped instead of imputed, so a sparse window costs confidence, not accuracy.
"""
from __future__ import annotations

import math
from typing import Optional, Sequence

from .features import FEATURE_VERSION, N_CONDITIONAL, N_FEATURES

MIN_TRAIN_SAMPLES = 5        # per feature, before it may be used at all
# How much of the keyboard a window must actually exercise to be judged. Counted
# over the conditional features only: global stats and zone shares are present in
# any non-empty window, so including them would let a window of one repeated key
# look well-evidenced.
MIN_SCORED_CONDITIONAL = 15


class ManhattanModel:
    def __init__(self, mean: list[float], mad: list[float], usable: list[bool],
                 feature_version: str = FEATURE_VERSION, n_train: int = 0) -> None:
        self.mean = mean
        self.mad = mad
        self.usable = usable
        self.feature_version = feature_version
        self.n_train = n_train

    @property
    def n_usable(self) -> int:
        return sum(self.usable)

    @classmethod
    def train(cls, vectors: Sequence[Sequence[float]],
              min_samples: int = MIN_TRAIN_SAMPLES) -> "ManhattanModel":
        mean = [math.nan] * N_FEATURES
        mad = [math.nan] * N_FEATURES
        usable = [False] * N_FEATURES
        for i in range(N_FEATURES):
            xs = [v[i] for v in vectors if not math.isnan(v[i])]
            if len(xs) < min_samples:
                continue
            m = sum(xs) / len(xs)
            a = sum(abs(x - m) for x in xs) / len(xs)
            if a <= 0.0:
                continue        # constant feature: carries no evidence, and would divide by zero
            mean[i], mad[i], usable[i] = m, a, True
        return cls(mean, mad, usable, n_train=len(vectors))

    def score(self, vector: Sequence[float]) -> Optional[float]:
        """Average scaled deviation, or None if the window is too sparse to judge."""
        total = 0.0
        k = 0
        k_conditional = 0
        for i in range(N_FEATURES):
            if self.usable[i]:
                x = vector[i]
                if not math.isnan(x):
                    total += abs(x - self.mean[i]) / self.mad[i]
                    k += 1
                    if i < N_CONDITIONAL:
                        k_conditional += 1
        if k_conditional < MIN_SCORED_CONDITIONAL or k == 0:
            return None
        return total / k

    def to_dict(self) -> dict:
        return {"feature_version": self.feature_version, "n_train": self.n_train,
                "mean": self.mean, "mad": self.mad, "usable": self.usable}

    @classmethod
    def from_dict(cls, d: dict) -> "ManhattanModel":
        return cls(d["mean"], d["mad"], d["usable"],
                   d.get("feature_version", FEATURE_VERSION), d.get("n_train", 0))


class LogManhattanModel(ManhattanModel):
    """V2 trains its own profile with the same evidence rules as V1.

    Dampen each scaled deviation before averaging, so a single unusual
    measurement has less influence. This is an experiment, not a calibrated
    probability. Applying the log AFTER averaging would leave EER unchanged.
    """

    def score(self, vector: Sequence[float]) -> float | None:
        total = 0.0
        count = conditional = 0
        for i, usable in enumerate(self.usable):
            if usable and not math.isnan(vector[i]):
                distance = abs(vector[i] - self.mean[i]) / self.mad[i]
                total += math.log1p(distance)
                count += 1
                conditional += i < N_CONDITIONAL
        return total / count if conditional >= MIN_SCORED_CONDITIONAL else None


def equal_error_rate(genuine: Sequence[float], impostor: Sequence[float]) -> tuple[float, float]:
    """(EER, threshold) for scores where LOW means genuine.

    Walks every midpoint between adjacent observed scores and returns the one
    where the two error rates are closest. Returns (nan, nan) if either side is
    empty, because an error rate over no samples is not a number.
    """
    if not genuine or not impostor:
        return math.nan, math.nan
    cuts = sorted(set(genuine) | set(impostor))
    candidates = [cuts[0] - 1.0]
    candidates += [(a + b) / 2 for a, b in zip(cuts, cuts[1:])]
    candidates += [cuts[-1] + 1.0]
    best = (math.inf, math.nan, math.nan)
    for t in candidates:
        far = sum(1 for s in impostor if s <= t) / len(impostor)   # impostor accepted
        frr = sum(1 for s in genuine if s > t) / len(genuine)      # owner rejected
        gap = abs(far - frr)
        if gap < best[0]:
            best = (gap, (far + frr) / 2, t)
    return best[1], best[2]
