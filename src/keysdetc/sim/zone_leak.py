"""How much text could an attacker infer from stored zone data?

Used by tests/agent/test_privacy.py and by `keysdetc-agent zone-leak`.
"""
from __future__ import annotations

import math
from collections import Counter
from pathlib import Path

from ..common.zones import zone_for
from .typist import key_for


def char_zone(ch: str) -> int:
    k = key_for(ch)
    return int(zone_for(k[0], k[1])) if k else -1


def word_pattern(word: str) -> tuple:
    return tuple(char_zone(c) for c in word.lower())


def unique_pattern_fraction(words: list[str]) -> float:
    """Fraction of words whose ordered zone pattern matches no other word."""
    pats = Counter(word_pattern(w) for w in words)
    return sum(1 for w in words if pats[word_pattern(w)] == 1) / max(len(words), 1)


def _det(m: list[list[int]]) -> int:
    """Exact integer determinant (Bareiss)."""
    n = len(m)
    if n == 0:
        return 1
    m = [r[:] for r in m]
    sign, prev = 1, 1
    for k in range(n - 1):
        if m[k][k] == 0:
            for i in range(k + 1, n):
                if m[i][k]:
                    m[k], m[i] = m[i], m[k]
                    sign = -sign
                    break
            else:
                return 0
        for i in range(k + 1, n):
            for j in range(k + 1, n):
                m[i][j] = (m[i][j] * m[k][k] - m[i][k] * m[k][j]) // prev
        prev = m[k][k]
    return sign * m[-1][-1]


def orderings_consistent_with_bag(zone_seq: list[int]) -> int:
    """Number of distinct zone sequences that produce the same digraph bag as zone_seq.

    = Eulerian trails of the digraph multigraph (BEST theorem), parallel edges
    indistinguishable. This is a lower bound on the attacker's ambiguity: they
    also do not know where the sequence starts, nor which letter each zone was.
    """
    edges = Counter(zip(zone_seq, zone_seq[1:]))
    if not edges:
        return 1
    s, t = zone_seq[0], zone_seq[-1]
    closed = edges.copy()
    closed[(t, s)] += 1
    nodes = sorted({a for a, _ in closed} | {b for _, b in closed})
    idx = {v: i for i, v in enumerate(nodes)}
    out = Counter()
    lap = [[0] * len(nodes) for _ in nodes]
    for (a, b), m in closed.items():
        out[a] += m
        lap[idx[a]][idx[a]] += m
        lap[idx[a]][idx[b]] -= m
    r = idx[s]
    minor = [[v for j, v in enumerate(row) if j != r] for i, row in enumerate(lap) if i != r]
    circuits = _det(minor) * math.prod(math.factorial(out[v] - 1) for v in nodes)
    return circuits // math.prod(math.factorial(m) for m in edges.values())


def report(wordlist: Path) -> str:
    words = sorted({w.strip().lower() for w in wordlist.read_text(errors="ignore").split() if w.strip().isalpha()})
    sample = ("please transfer the amount to the customer account before the branch closes today "
              "i will check the balance and approve the payment after the manager signs the voucher "
              "then we can update the ledger and send the report to head office by evening")
    seq = [char_zone(c) for c in sample]
    lines = [
        f"word list: {wordlist} ({len(words)} words)",
        f"ORDERED format: {unique_pattern_fraction(words):.1%} of words have a unique zone pattern "
        "(= directly recoverable when typing order is stored)",
        "BAG format: zone orderings consistent with one shuffled chunk of n keys:",
    ]
    for n in (15, 32, 64, 128):
        counts = [orderings_consistent_with_bag(seq[i:i + n]) for i in range(0, len(seq) - n, 5)]
        lines.append(f"   n={n:<4} min {min(counts):.2e}")
    return "\n".join(lines)
