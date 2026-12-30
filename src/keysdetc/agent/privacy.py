"""Turn bursts into what is actually stored / uploaded.

Why this exists
---------------
Zone ids alone do not make text unrecoverable if the *order* of keystrokes is
kept: with 6 letter zones and visible spaces, ~73% of English dictionary words
have a unique zone pattern (measure it: `python -m keysdetc.agent zone-leak`).

So the default format ("bag") destroys the order:

* each burst becomes digraph records  (zone_a, zone_b, dwell_a_ns, dd_ns)
  - dwell_a = up(a) - down(a),  dd = down(b) - down(a)   [ud = dd - dwell_a]
  - no absolute timestamps, and no value is shared between two records, so
    records cannot be chained back together by matching numbers;
* records from consecutive bursts of the same (category, layout) are pooled
  until there are at least `chunk_min` of them, then shuffled with a CSPRNG
  and emitted as one chunk. Pools that never fill are discarded, not flushed.

With >= 64 records a chunk is consistent with >= ~1e16 different zone
orderings (see tests/agent/test_privacy.py), each of which maps to many texts.
Every feature in the spec (dwell per zone, flight per zone pair, speed,
backspace/shift ratios, pause histogram) is still computable.

"ordered" format keeps (t_down, t_up, zone) per burst exactly as originally
specified. It is there for comparison only; see the warning in the README.
"""
from __future__ import annotations

import secrets
import uuid
from typing import Callable

from ..common.digraph import digraphs  # noqa: F401  (re-exported)
from .pipeline import Burst

_rng = secrets.SystemRandom()


class Privatizer:
    def __init__(self, emit: Callable[[dict], None], *, fmt: str = "bag", chunk_min: int = 64) -> None:
        if fmt not in ("bag", "ordered"):
            raise ValueError(f"unknown event format {fmt!r}")
        self._emit = emit
        self._fmt = fmt
        self._chunk_min = max(chunk_min, 64)     # config may raise it, never lower it
        self._pools: dict[tuple[str, str], dict] = {}

    def add(self, burst: Burst) -> None:
        if self._fmt == "ordered":
            self._emit({
                "format": "ordered",
                "burst_id": burst.burst_id,
                "category": burst.category,
                "layout": burst.layout,
                "started_at_ns": burst.started_at_ns,
                "n_keys": len(burst.events),
                "events": [list(e) for e in burst.events],
            })
            return
        key = (burst.category, burst.layout)
        pool = self._pools.setdefault(key, {"t0": burst.started_at_ns, "n_keys": 0, "rec": []})
        pool["rec"].extend(digraphs(burst.events))
        pool["n_keys"] += len(burst.events)
        if len(pool["rec"]) >= self._chunk_min:
            del self._pools[key]
            _rng.shuffle(pool["rec"])
            self._emit({
                "format": "bag",
                "burst_id": str(uuid.uuid4()),          # fresh id: chunk, not a burst
                "category": burst.category,
                "layout": burst.layout,
                # second resolution is plenty for the chronological split
                "started_at_ns": pool["t0"] // 1_000_000_000 * 1_000_000_000,
                "n_keys": pool["n_keys"],
                "events": pool["rec"],
            })

    def pending_keys(self) -> int:
        return sum(p["n_keys"] for p in self._pools.values())

    def clear(self) -> None:
        self._pools.clear()
