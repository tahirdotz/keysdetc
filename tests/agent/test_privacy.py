"""Stored data contains no key identities and text cannot be rebuilt from it.

What is proven here, on the bytes that are actually written to disk / uploaded:
 1. schema: only small zone ids and durations, nothing else;
 2. indistinguishability: different texts produce byte-identical records;
 3. the default "bag" format keeps no typing order: a chunk is consistent with
    an astronomical number of zone sequences, so a dictionary attack has
    nothing to work on;
 4. a concrete attacker (dictionary decoder) that DOES succeed against the
    ordered format recovers nothing from the bag format.
"""
import json
import random

import pytest

from keysdetc.agent.pipeline import KeystrokeProcessor
from keysdetc.agent.privacy import Privatizer, digraphs
from keysdetc.agent.store import Store
from keysdetc.common.zones import N_ZONES
from keysdetc.sim.typist import FakeProvider, feed, type_text
from keysdetc.sim.zone_leak import char_zone, orderings_consistent_with_bag, word_pattern

TEXT = ("please transfer five lakh taka from the savings account to the vendor today "
        "and tell the branch manager that the voucher is signed and the ledger is updated "
        "the customer will collect the pay order from the counter after lunch tomorrow")
SECRET_WORDS = TEXT.split()

# rotate every letter to another letter of the same zone: q->w->e->r->t->q ...
_ROT = {}
for grp in ("qwert", "asdfg", "zxcvb", "yuiop", "hjkl", "nm"):
    for i, c in enumerate(grp):
        _ROT[c] = grp[(i + 1) % len(grp)]


def record(text, tmp_path, fmt, seed=7, name="d"):
    """Type `text` through the real pipeline into a real Store; return decrypted chunks."""
    store = Store(tmp_path / f"{name}-{fmt}", key=b"\x01" * 32)
    priv = Privatizer(store.add, fmt=fmt)
    proc = KeystrokeProcessor(FakeProvider("messaging"), priv.add)
    feed(proc, type_text(text, rng=random.Random(seed)))
    return store, store.peek(100)


@pytest.mark.parametrize("fmt", ["bag", "ordered"])
def test_stored_payload_schema_has_no_key_identity(tmp_path, fmt):
    _, chunks = record(TEXT, tmp_path, fmt)
    assert chunks
    for c in chunks:
        assert set(c) == {"format", "burst_id", "category", "layout", "started_at_ns", "n_keys", "events"}
        for r in c["events"]:
            assert all(type(v) is int for v in r)
            if fmt == "bag":
                za, zb, dwell, dd = r
                assert 0 <= za < N_ZONES and 0 <= zb < N_ZONES
                assert 0 < dwell < 2_000_000_000 and 0 < dd <= 1_500_000_000
            else:
                assert len(r) == 3 and 0 <= r[2] < N_ZONES


def test_database_file_is_encrypted_at_rest(tmp_path):
    store, chunks = record(TEXT, tmp_path, "bag")
    store.close()
    raw = b"".join(p.read_bytes() for p in store.data_dir.glob("buffer.db*"))
    assert b"messaging" not in raw and b"events" not in raw and b"zone" not in raw
    with pytest.raises(Exception):
        Store(store.data_dir, key=b"\x02" * 32).peek(1)               # wrong key cannot read


@pytest.mark.parametrize("fmt", ["bag", "ordered"])
def test_different_texts_are_indistinguishable_in_storage(tmp_path, fmt):
    other = "".join(_ROT.get(c, c) for c in TEXT)
    assert other != TEXT and other.split()[0] != "please"
    _, a = record(TEXT, tmp_path, fmt, name="a")
    _, b = record(other, tmp_path, fmt, name="b")

    def canon(chunks):
        return sorted(sorted(map(tuple, c["events"])) for c in chunks)

    assert canon(a) == canon(b)       # same stored records -> the text is not determined by them


def test_bag_format_does_not_keep_typing_order(tmp_path):
    _, chunks = record(TEXT, tmp_path, "bag")
    for c in chunks:
        ev = c["events"]
        assert len(ev) >= 64
        chained = sum(1 for x, y in zip(ev, ev[1:]) if x[1] == y[0])
        assert chained < 0.6 * len(ev)                # in typing order this would be 100%
        # no absolute timestamps, and no number shared between records to chain them with
        assert max(max(r[2], r[3]) for r in ev) < 10_000_000_000
        assert c["started_at_ns"] % 1_000_000_000 == 0


def test_bag_records_cannot_be_rechained_by_matching_values():
    ev = [(d, u, z) for d, u, z in zip(range(0, 5000, 100), range(70, 5070, 100), [1, 2, 3] * 17)]
    recs = digraphs(ev)
    assert len(recs) == len(ev) - 1
    # each record describes key a's dwell and the a->b interval only: key b's dwell is absent
    assert all(r[2] == 70 and r[3] == 100 for r in recs)


def test_chunk_is_consistent_with_astronomically_many_orderings():
    seq = [char_zone(c) for c in TEXT]
    worst = min(orderings_consistent_with_bag(seq[i:i + 65]) for i in range(0, len(seq) - 65, 3))
    assert worst > 10 ** 15


def test_small_pools_are_never_emitted(tmp_path):
    _, chunks = record("this short message has forty keys in it ok", tmp_path, "bag")
    assert chunks == []               # < 64 records: kept in memory, never written


def _dictionary_attack(zone_sequence, lexicon):
    """Attacker: split on SPACE zone, look each zone pattern up in a lexicon of known words."""
    by_pattern = {}
    for w in lexicon:
        by_pattern.setdefault(word_pattern(w), []).append(w)
    space = char_zone(" ")
    words, cur = [], []
    for z in zone_sequence + [space]:
        if z == space:
            cands = by_pattern.get(tuple(cur), [])
            if len(cands) == 1:
                words.append(cands[0])
            cur = []
        else:
            cur.append(z)
    return words


def test_dictionary_attack_works_on_ordered_but_fails_on_bag(tmp_path):
    lexicon = sorted(set(SECRET_WORDS))                    # best case for the attacker: knows the vocabulary
    # ordered format: the attack really recovers words -> this is why it is not the default
    _, ordered = record(TEXT, tmp_path, "ordered")
    seq = [e[2] for c in ordered for e in c["events"]]
    recovered = _dictionary_attack(seq, lexicon)
    assert len(recovered) > 0.5 * len(SECRET_WORDS)

    # bag format: best effort re-chaining (greedy walk over the digraph records), same attack
    _, bag = record(TEXT, tmp_path, "bag")
    rng = random.Random(0)
    best = 0
    for c in bag:
        for _ in range(200):
            pool = [r[:2] for r in c["events"]]
            rng.shuffle(pool)
            walk = list(pool.pop())
            while pool:
                nxt = next((i for i, r in enumerate(pool) if r[0] == walk[-1]), None)
                if nxt is None:
                    break
                walk.append(pool.pop(nxt)[1])
            got = _dictionary_attack(walk, lexicon)
            # count only words in their true position-independent multiset: generous to the attacker
            long_hits = [w for w in got if len(w) >= 6]
            best = max(best, len(long_hits))
    assert best <= 2, "re-chaining a shuffled chunk should not yield the long words of the text"


def test_json_payload_contains_no_characters_of_the_text(tmp_path):
    _, chunks = record(TEXT, tmp_path, "bag")
    blob = json.dumps([c["events"] for c in chunks])
    assert set(blob) <= set("0123456789[], ")
