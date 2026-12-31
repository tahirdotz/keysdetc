"""Reproduce the paired public benchmark with the actual zone feature extractor."""
import argparse
import math
from collections import defaultdict
from pathlib import Path
from statistics import median, quantiles

from cmu_study import (PEOPLE, errors, operating_point, paired_interval, rates, read_cmu)
from keysdetc.common.features import extract
from keysdetc.study.models import Panel

CMU = (14, 0, 3, 0, 6, 0, 3, 1, 5, 4)
LAB = (3, 4, 1, 3, 8, 5, 3, 1, 3, 2)


def vector(rows, zones):
    records, same, opposite = [], [], []
    for row in rows:
        for j, (a, b) in enumerate(zip(zones, zones[1:])):
            h, d = row[j], row[10 + j]
            records.append([a, b, round(h*1e9), round(d*1e9)])
            if max(a, b) < 6:
                (same if a//3 == b//3 else opposite).append((d, h))
    holds = [r[i] for r in rows for i in range(10)]
    dd = [r[i] for r in rows for i in range(10, 19)]
    ud = [r[10+i] - r[i] for r in rows for i in range(9)]
    v = [median(col) for col in zip(*rows)]
    v.extend(median(r[10+i] - r[i] for r in rows) for i in range(9))
    for series in (holds, dd, ud):
        q = quantiles(series, method="inclusive")
        v.extend([median(series), q[2]-q[0]])
    v += [sum(x < 0 for x in ud)/len(ud), sum(x > 0.5 for x in dd)/len(dd)]
    for fn in (lambda x: median(d for d, h in x),
               lambda x: median(d-h for d, h in x),
               lambda x: sum(d < h for d, h in x)/len(x)):
        v.append(fn(same) - fn(opposite))
    return extract(records), v


def experiment(sessions, repeats):
    data = defaultdict(list)
    for person, subject in enumerate(sorted({s for s, _ in sessions})):
        for session in range(1, 9):
            phase = 0 if session <= 4 else 1 if session <= 6 else 2
            rows = sessions[subject, session]
            for start in range(1, 52-repeats, repeats):
                data[person, phase].append(vector([rows[i] for i in range(start, start+repeats)], CMU))
    # Two non-overlapping sessions per evaluation phase, exactly balanced.
    trials = {1: defaultdict(list), 2: defaultdict(list)}
    for owner in range(PEOPLE):
        panel = Panel(data[owner, 0])
        for phase in (1, 2):
            for person in range(PEOPLE):
                for block in data[person, phase]:
                    for name, score in panel.scores(block).items():
                        if score is None or not math.isfinite(score):
                            raise ValueError(f"{name} abstained, full coverage required")
                        trials[phase][name].append((owner, person, score))
    print(f"\n{10*repeats} holds / {9*repeats} within-prompt pairs")
    print("Arm               EER     FAR     FRR    HTER   HTER minus zones (pp, 95% paired)")
    counts = {}
    per_person = 2*(50//repeats)
    for name, test in trials[2].items():
        assert len(test) == PEOPLE**2 * per_person
        _, threshold = operating_point(trials[1][name], 2)
        eer, _ = operating_point(test, 2)
        counts[name] = errors(test, 2, threshold)
        far, frr = rates(counts[name], per_person*PEOPLE)
        hter = (far+frr)/2
        if name == "zones":
            base = hter
            interval = ""
        else:
            lo, hi = paired_interval(counts["zones"], counts[name], per_person)
            interval = f"{100*(hter-base):+6.2f}  [{100*lo:+.2f}, {100*hi:+.2f}]"
        print(f"{name:14} {eer:7.2%} {far:7.2%} {frr:7.2%} {hter:7.2%}  {interval}".rstrip())
    lo, hi = paired_interval(counts["compact19"], counts["sides22"], per_person)
    print(f"Sides minus compact 95% interval (pp) [{100*lo:+.2f}, {100*hi:+.2f}]")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("csv", type=Path)
    data = read_cmu(parser.parse_args().csv)
    print("CMU fixed prompt | 51 people | train 1-4 | calibrate 5-6 | test 7-8")
    for n in (5, 10, 20):
        experiment(data, n)
