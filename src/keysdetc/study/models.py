"""Fit every arm on the same blocks. Larger scores mean more unusual timing."""
import math
from statistics import fmean

from ..common.manhattan import LogManhattanModel, ManhattanModel


def dense(train, indices):
    # Preserve constant-feature exclusions even if averaging decimal values
    # introduces a small rounding error.
    profile = {}
    for i in indices:
        values = [r[i] for r in train]
        if min(values) == max(values):
            continue
        mean = fmean(values)
        profile[i] = mean, fmean(abs(x - mean) for x in values)
    return profile


class Panel:
    def __init__(self, blocks):
        zones, positions = zip(*blocks)
        self.base = ManhattanModel.train(zones)
        self.log = LogManhattanModel.train(zones)
        self.profiles = {
            "holds10": dense(positions, range(10)),
            "compact19": dense(positions, range(19)),
            "rich36": dense(positions, range(36)),
            "sides22": dense(positions, [*range(19), 36, 37, 38]),
        }

    def scores(self, block):
        zones, x = block
        results = {"zones": self.base.score(zones), "zones_log": self.log.score(zones)}
        for name, profile in self.profiles.items():
            ds = [abs(x[i] - m) / scale for i, (m, scale) in profile.items()]
            results[name] = fmean(ds) if ds else None
            results[name + "_log"] = fmean(map(math.log1p, ds)) if ds else None
        a, b = results["zones"], results["compact19"]
        results["fusion"] = (a + b) / 2 if a is not None and b is not None else None
        return results
