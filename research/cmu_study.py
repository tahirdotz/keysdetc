"""Paired fixed-prompt experiment. No keyboard, network or database access."""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import os
import random
import subprocess
from collections import Counter, defaultdict
from contextlib import contextmanager
from itertools import groupby
from pathlib import Path
from statistics import median, quantiles
from tempfile import TemporaryDirectory

SHA256 = "b11d23538b1865fa6ecf4e8b78567caa312e9c1027604bb022fcc6ad7eaa7a33"
PEOPLE = 51
CSC = Path(os.getenv("WINDIR", "C:/Windows")) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
# CMU hold columns in prompt order, excluding Return. Group by KeySDetc
# physical QWERTY zone. Shift.r is one CMU hold measurement.
KEYS = ("period", "t", "i", "e", "five", "Shift.r", "o", "a", "n", "l")
ZONES = ((0,), (1, 3, 5), (2, 6), (4,), (7,), (8,), (9,))
POSITIONS = tuple((i,) for i in range(len(KEYS)))
# Both arms of the follow-up use identical extra timing features. The final
# nine columns are DD measurements, grouped by the two physical zones.
DD_NAMES = tuple(f"DD.{a}.{b}" for a, b in zip(KEYS, KEYS[1:]))


def transition_groups():
    zone = {i: z for z, group in enumerate(ZONES) for i in group}
    pairs = defaultdict(list)
    for i in range(len(DD_NAMES)):
        pairs[zone[i], zone[i + 1]].append(len(KEYS) + i)
    return tuple(tuple(indices) for indices in pairs.values())


def read_cmu(path):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError("Expected the original CMU DSL-StrongPasswordData.csv file.")
    sessions = defaultdict(dict)
    for row in csv.DictReader(io.StringIO(data.decode("ascii"))):
        session = (row["subject"], int(row["sessionIndex"]))
        holds = tuple(float(row["H." + key]) for key in KEYS)
        sessions[session][int(row["rep"])] = holds + tuple(float(row[k]) for k in DD_NAMES)
    if len(sessions) != PEOPLE * 8 or any(len(s) != 50 for s in sessions.values()):
        raise ValueError("Incomplete CMU sessions.")
    return sessions


def features(sessions, repeats, groups):
    """With groups=None, send the complete numeric block to TimingFeatures.cs."""
    people = sorted({subject for subject, _ in sessions})
    for person, subject in enumerate(people):
        for session in range(1, 9):
            phase = 0 if session <= 4 else 1 if session <= 6 else 2
            rows = sessions[subject, session]
            for start in range(1, len(rows) - repeats + 2, repeats):
                block = range(start, start + repeats)
                if groups is None:
                    yield [person, phase, *(v for r in block for v in rows[r])]
                else:
                    yield [person, phase, *(median(rows[r][i] for r in block for i in group)
                                            for group in groups)]


@contextmanager
def scorer(csc=CSC):
    with TemporaryDirectory() as tmp:
        exe = Path(tmp) / "DwellScores.exe"
        subprocess.run([str(csc), "/nologo", "/optimize+", "/out:" + str(exe),
                        str(Path(__file__).with_name("DwellScores.cs")),
                        str(Path(__file__).with_name("TimingFeatures.cs"))], check=True)
        yield exe


def score(exe, windows, rich=False):
    payload = "".join(",".join(map(str, row)) + "\n" for row in windows)
    result = subprocess.run([str(exe)] + (["--rich"] if rich else []),
                            input=payload, stdout=subprocess.PIPE,
                            text=True, check=True)
    trials = {1: [], 2: []}
    for owner, typist, phase, linear, log in csv.reader(io.StringIO(result.stdout)):
        trials[int(phase)].append((int(owner), int(typist), float(linear), float(log)))
    return trials


def operating_point(trials, column):
    """Nearest equal-error point, moving tied scores together. Low accepts."""
    genuine = sum(a == b for a, b, *_ in trials)
    other = len(trials) - genuine
    if not genuine or not other:
        raise ValueError("Both genuine and other-typist trials are required.")
    rejected, accepted = genuine, 0
    best = (1.0, 0.5, float("-inf"))
    by_score = lambda row: row[column]
    for value, tied in groupby(sorted(trials, key=by_score), key=by_score):
        for a, b, *_ in tied:
            rejected -= a == b
            accepted += a != b
        far, frr = accepted / other, rejected / genuine
        best = min(best, (abs(far - frr), (far + frr) / 2, value))
        if far >= frr:
            break
    return best[1:]


def errors(trials, column, threshold):
    # Per-pair counts stay in memory for paired resampling.
    return Counter((r[0], r[1]) for r in trials
                   if (r[column] <= threshold) != (r[0] == r[1]))


def rates(counts, n):
    misses = sum(v for (a, b), v in counts.items() if a == b)
    return (sum(counts.values()) - misses) / (n * (PEOPLE - 1)), misses / n


def paired_interval(left, right, per_person):
    """95% percentile interval for right minus left half total error, fixed fits.

    Resample identities in both roles together. No self-pair becomes an impostor.
    The CMU design has the same number of test windows for every person.
    """
    delta = [(a, b, right[a, b] - left[a, b]) for a, b in sorted(left.keys() | right.keys())
             if left[a, b] != right[a, b]]
    rng = random.Random(2026)
    draws = []
    for _ in range(2000):
        weights = [0] * PEOPLE
        for person in rng.choices(range(PEOPLE), k=PEOPLE):
            weights[person] += 1
        pairs = PEOPLE ** 2 - sum(w * w for w in weights)
        genuine = other = 0
        for a, b, change in delta:
            if a == b:
                genuine += weights[a] * change
            else:
                other += weights[a] * weights[b] * change
        if pairs:
            draws.append((genuine / PEOPLE + other / pairs) / (2 * per_person))
    q = quantiles(draws, n=40, method="inclusive")
    return q[0], q[-1]


def study(exe, sessions, extra=(), rich=False):
    if rich:
        print("Fixed positions: holds + exact pair DD versus all 36 features (exploratory)")
        arms = (("compact", tuple((i,) for i in range(19))), ("rich", None))
    else:
        print("Hold medians + zone-pair DD medians (exploratory)" if extra else "Hold medians only")
        arms = (("zones", ZONES + extra), ("positions", POSITIONS + extra))
    print("CMU fixed prompt | 51 typists | enrol 1-4 | calibrate 5-6 | test 7-8")
    print("Holds Group     Score      Genuine   Other    Test EER    FAR     FRR    HTER")
    for repeats in (5, 10, 20):
        per_person = 2 * (50 // repeats)
        n = PEOPLE * per_person
        outcomes = {}
        for group, mapping in arms:
            trials = score(exe, features(sessions, repeats, mapping), rich=mapping is None)
            expected = PEOPLE * PEOPLE
            for rows in trials.values():
                counts = Counter((r[0], r[1]) for r in rows)
                if len(counts) != expected or set(counts.values()) != {per_person}:
                    raise ValueError("Unbalanced study trials.")
            for column, model in enumerate(("scaled", "log"), 2):
                _, threshold = operating_point(trials[1], column)
                eer, _ = operating_point(trials[2], column)
                mistakes = errors(trials[2], column, threshold)
                far, frr = rates(mistakes, n)
                hter = (far + frr) / 2
                outcomes[group, model] = mistakes, hter
                print(f"{repeats*10:5} {group:9} {model:9} {n:8} {n*(PEOPLE-1):7}"
                      f" {eer:10.2%} {far:7.2%} {frr:7.2%} {hter:7.2%}")
        first, second = (arm[0] for arm in arms)
        for a, b in [((first, "scaled"), (second, "scaled")),
                     ((first, "scaled"), (first, "log")),
                     ((second, "scaled"), (second, "log")),
                     ((first, "log"), (second, "log"))]:
            left, x = outcomes[a]
            right, y = outcomes[b]
            low, high = paired_interval(left, right, per_person)
            print(f"  HTER {'/'.join(b)} minus {'/'.join(a)}: {100*(y-x):+.2f} pp"
                  f" (paired 95% interval {100*low:+.2f} to {100*high:+.2f})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--csc", type=Path, default=CSC)
    parser.add_argument("--rich", action="store_true", help="run the 19 vs 36 feature study")
    args = parser.parse_args()
    sessions = read_cmu(args.csv)
    with scorer(args.csc) as exe:
        if args.rich:
            study(exe, sessions, rich=True)
        else:
            study(exe, sessions)
            study(exe, sessions, transition_groups())
