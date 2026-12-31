"""Individual-key twin of privacy.py. Same pooling, same CSPRNG shuffle.

Records are [key_a, key_b, dwell_a_ns, dd_ns] - identical shape to the zone
format, only the ids address ~128 physical keys instead of 15 zones. Nothing
about the zone path changes, so both models can be scored on the same bursts.
"""
from __future__ import annotations

import secrets
import uuid
from typing import Callable

from .pipeline import Burst

_rng = secrets.SystemRandom()


def key_digraphs(events: list) -> list[list[int]]:
    """[(t_down, t_up, key_id)] -> [[key_a, key_b, dwell_a, dd]]. N keys give N-1."""
    return [[k0, k1, u0 - d0, d1 - d0]
            for (d0, u0, k0), (d1, _u1, k1) in zip(events, events[1:])]


class KeyPrivatizer:
    def __init__(self, emit: Callable[[dict], None], *, chunk_min: int = 64) -> None:
        self._emit = emit
        self._chunk_min = max(chunk_min, 64)
        self._pools: dict[tuple[str, str], dict] = {}

    def add(self, burst: Burst) -> None:
        if not burst.key_events:
            return
        key = (burst.category, burst.layout)
        pool = self._pools.setdefault(key, {"t0": burst.started_at_ns, "n_keys": 0, "rec": []})
        pool["rec"].extend(key_digraphs(burst.key_events))
        pool["n_keys"] += len(burst.key_events)
        if len(pool["rec"]) >= self._chunk_min:
            del self._pools[key]
            _rng.shuffle(pool["rec"])
            self._emit({
                "format": "keybag",
                "burst_id": str(uuid.uuid4()),
                "category": burst.category,
                "layout": burst.layout,
                "started_at_ns": pool["t0"] // 1_000_000_000 * 1_000_000_000,
                "n_keys": pool["n_keys"],
                "events": pool["rec"],
            })

    def pending_keys(self) -> int:
        return sum(p["n_keys"] for p in self._pools.values())

    def clear(self) -> None:
        self._pools.clear()
