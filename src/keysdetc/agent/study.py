"""Submit a completed C# keylogger block to the fixed-prompt study service."""
from __future__ import annotations

import json
import math
from pathlib import Path
from statistics import median, quantiles

import requests

TARGET = "play music"
ZONES = [3, 4, 1, 3, 8, 5, 3, 1, 3, 2]


def _quantile(xs, p):
    xs = sorted(xs)
    x = (len(xs) - 1) * p
    i = int(x)
    return xs[i] + (x - i) * (xs[min(len(xs) - 1, math.ceil(x))] - xs[i])


def _median(xs):
    return _quantile(xs, .5)


def _iqr(xs):
    return _quantile(xs, .75) - _quantile(xs, .25)


def _fraction(xs, f):
    return sum(1 for x in xs if f(x)) / len(xs)


def summarize(rows):
    """Exact Python port of study/exercise.js summarize(rows)."""
    records = []
    for row in rows:
        for i, (a, b) in enumerate(zip(ZONES, ZONES[1:])):
            records.append({"a": a, "b": b, "h": row[i], "d": row[i + 10],
                            "u": row[i + 10] - row[i]})
    holds = [row[i] for row in rows for i in range(10)]
    h = [r["h"] for r in records]
    d = [r["d"] for r in records]
    u = [r["u"] for r in records]
    overlap = _fraction(u, lambda x: x < 0)
    pause = _fraction(d, lambda x: x > .5)
    positions = [_median([row[i] for row in rows]) for i in range(19)]
    positions += [_median([row[10 + i] - row[i] for row in rows]) for i in range(9)]
    for xs in (holds, d, u):
        positions += [_median(xs), _iqr(xs)]
    positions += [overlap, pause]
    letters = [r for r in records if r["a"] < 6 and r["b"] < 6]
    same = [r for r in letters if (r["a"] < 3) == (r["b"] < 3)]
    opposite = [r for r in letters if (r["a"] < 3) != (r["b"] < 3)]
    for stat in (
        lambda xs: _median([r["d"] for r in xs]),
        lambda xs: _median([r["u"] for r in xs]),
        lambda xs: _fraction(xs, lambda r: r["u"] < 0),
    ):
        positions.append(stat(same) - stat(opposite))

    dwell = [[r["h"] for r in records if r["a"] == a] for a in range(15)]
    left = lambda a: a < 3
    right = lambda a: 3 <= a < 6
    groups = [
        [r["d"] for r in records if f(r["a"]) and g(r["b"])]
        for f, g in ((left, left), (right, right), (left, right), (right, left))
    ]
    groups += [
        [r["d"] for r in records if r["a"] == r["b"]],
        [r["d"] for r in records if r["b"] == 8],
        [r["d"] for r in records if r["a"] == 8],
        [], [], [], [], [],
    ]
    med = lambda xs: 1000 * _median(xs) if len(xs) >= 3 else None
    spread = lambda xs: 1000 * _iqr(xs) if len(xs) >= 5 else None
    zones = [med(xs) for xs in dwell] + [spread(xs) for xs in dwell]
    zones += [med(xs) for xs in groups] + [spread(xs) for xs in groups]
    common = [0, 1, 2, 3, 4, 5, 8]
    for a in common:
        for b in common:
            zones.append(med([r["d"] for r in records if r["a"] == a and r["b"] == b]))
    zones += [med(h), spread(h), med(d), spread(d), med(u), overlap, pause]
    zones += [len(xs) / len(records) for xs in dwell]
    return {"zones": zones, "positions": positions}


def read_block(path: Path):
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("target") != TARGET:
        raise ValueError("block target is not 'play music'")
    rows = data.get("rows")
    freq = data.get("clock_ticks_per_second")
    if not isinstance(rows, list) or len(rows) != 5 or not isinstance(freq, (int, float)) or freq <= 0:
        raise ValueError("block must contain five rows and a positive clock frequency")
    seconds = []
    for row in rows:
        if not isinstance(row, list) or len(row) != 19:
            raise ValueError("each block row must contain 19 timing values")
        seconds.append([x / freq for x in row])
    return summarize(seconds)


def submit(url: str, token: str, payload, ca_bundle=True, idempotency_key=None):
    headers = {"Authorization": "Bearer " + token}
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    base = url.rstrip("/")
    r = requests.post(base + "/block/0", headers=headers, timeout=(5, 30), verify=ca_bundle)
    r.raise_for_status()
    state = r.json()
    step = state["completed"] + 1
    if step > state["limit"]:
        raise ValueError("study session is already complete")
    r = requests.post(base + "/block/" + str(step), headers=headers, json=payload,
                      timeout=(5, 30), verify=ca_bundle)
    r.raise_for_status()
    return r.json()
