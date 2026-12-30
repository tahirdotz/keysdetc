"""Ordered keystrokes -> digraph records. Shared by the agent and the server."""
from __future__ import annotations


def digraphs(events: list) -> list[list[int]]:
    """[(t_down, t_up, zone)] sorted by t_down -> [[zone_a, zone_b, dwell_a, dd]].

    dwell_a = up(a) - down(a);  dd = down(b) - down(a);  (ud = dd - dwell_a)
    N keystrokes give N-1 records. No value is shared between two records.
    """
    out = []
    for (d0, u0, z0), (d1, _u1, z1) in zip(events, events[1:]):
        out.append([z0, z1, u0 - d0, d1 - d0])
    return out
