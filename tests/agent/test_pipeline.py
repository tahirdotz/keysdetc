"""Burst segmentation, shortcut/paste filtering, password-field dropping."""
from keysdetc.agent.pipeline import NS_PER_MS, Context, KeystrokeProcessor, RawKeyEvent
from keysdetc.common.zones import VK_INSERT, VK_LCONTROL, VK_LSHIFT, VK_LWIN, VK_PACKET, Zone
from keysdetc.sim.typist import FakeProvider, combo, feed, type_text

S = 1_000_000_000
LONG = "the quick brown fox jumps over the lazy dog"          # 43 keys
V = (ord("V"), 0x2F)


def make(**kw):
    out = []
    prov = FakeProvider()
    proc = KeystrokeProcessor(prov, out.append, **kw)
    return proc, prov, out


# ---------------------------------------------------------------- bursts
def test_one_burst_with_only_zones_and_timings():
    proc, _, out = make()
    feed(proc, type_text(LONG))
    assert len(out) == 1
    b = out[0]
    assert len(b.events) == len(LONG)
    assert all(u > d for d, u, _ in b.events)
    assert [d for d, _, _ in b.events] == sorted(d for d, _, _ in b.events)
    assert b.events[3][2] == Zone.SPACE and b.events[0][2] == Zone.L_TOP


def test_gap_longer_than_1500ms_splits_bursts():
    proc, _, out = make()
    a = type_text(LONG)
    b = type_text(LONG, start_ns=a[-1].ts_ns + 1600 * NS_PER_MS)
    feed(proc, a + b)
    assert [len(x.events) for x in out] == [len(LONG), len(LONG)]


def test_gap_just_under_limit_does_not_split():
    proc, _, out = make()
    a = type_text(LONG, flight_ms=(100, 0), dwell_ms=(50, 0))
    last_down = max(e.ts_ns for e in a if e.down)
    b = type_text(LONG, start_ns=last_down + 1300 * NS_PER_MS, flight_ms=(100, 0), dwell_ms=(50, 0))
    feed(proc, a + b)
    assert [len(x.events) for x in out] == [2 * len(LONG)]


def test_short_bursts_are_discarded():
    proc, _, out = make()
    feed(proc, type_text("hello there"))                        # 11 keys < 15
    assert out == []
    assert proc.counters[("other", "dropped_short_burst")] == 1


def test_idle_tick_seals_burst_without_further_typing():
    proc, _, out = make()
    ev = type_text(LONG)
    for e in ev:
        proc.process(e)
    assert out == []
    proc.tick(ev[-1].ts_ns + 1000 * NS_PER_MS)
    assert out == []
    proc.tick(ev[-1].ts_ns + 2000 * NS_PER_MS)
    assert len(out) == 1


def test_category_change_splits_burst_and_tags_each_part():
    proc, prov, out = make()
    a = type_text(LONG)
    for e in a:
        proc.process(e)
    prov.set(category="office")
    feed(proc, type_text(LONG, start_ns=a[-1].ts_ns + 200 * NS_PER_MS))
    assert [b.category for b in out] == ["other", "office"]


def test_auto_repeat_counts_as_one_keystroke():
    proc, _, out = make()
    ev = type_text(LONG)
    t = ev[-1].ts_ns + 100 * NS_PER_MS
    held = [RawKeyEvent(t + i * 30 * NS_PER_MS, ord("A"), 0x1E, False, False, True) for i in range(20)]
    held.append(RawKeyEvent(t + 700 * NS_PER_MS, ord("A"), 0x1E, False, False, False))
    feed(proc, ev + held)
    assert len(out[0].events) == len(LONG) + 1
    d, u, _ = out[0].events[-1]
    assert u - d == 700 * NS_PER_MS


def test_shift_is_recorded_as_left_or_right_zone():
    proc, _, out = make()
    feed(proc, type_text("Hello World this is Typed With Capitals"))
    zones = [z for _, _, z in out[0].events]
    assert Zone.SHIFT_L in zones and Zone.SHIFT_R in zones


def test_epoch_offset_applied():
    proc, _, out = make(epoch_offset_ns=1_700_000_000 * S)
    feed(proc, type_text(LONG, start_ns=5 * S))
    assert 1_700_000_005 * S <= out[0].started_at_ns < 1_700_000_006 * S


# ----------------------------------------------------- shortcuts / paste
def test_ctrl_v_paste_is_dropped_and_breaks_the_burst():
    proc, _, out = make()
    a = type_text(LONG)
    paste = combo(VK_LCONTROL, 0x1D, *V, at_ns=a[-1].ts_ns + 200 * NS_PER_MS)
    b = type_text(LONG, start_ns=paste[-1].ts_ns + 200 * NS_PER_MS)
    feed(proc, a + paste + b)
    assert [len(x.events) for x in out] == [len(LONG), len(LONG)]     # V and Ctrl appear nowhere
    assert Zone.MODIFIER_OTHER not in {z for x in out for _, _, z in x.events}
    assert proc.counters[("other", "dropped_shortcut")] == 1


def test_only_shortcuts_produce_nothing():
    proc, _, out = make()
    ev, t = [], 0
    for i in range(40):                                               # 40 x Ctrl+<key>, Alt+<key>, Win+<key>
        mod = [(VK_LCONTROL, 0x1D), (0xA4, 0x38), (VK_LWIN, 0x5B)][i % 3]
        ev += combo(*mod, ord("A") + i % 26, 0x1E, at_ns=t)
        t += 300 * NS_PER_MS
    feed(proc, ev)
    assert out == []


def test_shift_insert_paste_is_dropped():
    proc, _, out = make()
    a = type_text(LONG)
    t = a[-1].ts_ns + 100 * NS_PER_MS
    paste = combo(VK_LSHIFT, 0x2A, VK_INSERT, 0x52, at_ns=t)
    feed(proc, a + paste)
    # The lone Shift tap was pressed before the paste was recognised; Insert itself is never stored.
    assert len(out) == 1 and len(out[0].events) == len(LONG)


def test_stuck_modifier_after_missed_keyup_does_not_block_forever():
    proc, _, out = make()
    win_l = [RawKeyEvent(0, VK_LWIN, 0x5B, True, False, True),        # Win+L: key-ups never arrive
             RawKeyEvent(50 * NS_PER_MS, ord("L"), 0x26, False, False, True)]
    feed(proc, win_l + type_text(LONG, start_ns=60 * S))
    assert len(out) == 1 and len(out[0].events) == len(LONG)


# -------------------------------------------------------- password fields
def test_password_field_is_never_recorded():
    proc, prov, out = make()
    prov.set(password=True)
    feed(proc, type_text("correct horse battery staple and more secret text"))
    assert out == []
    assert proc.counters[("other", "dropped_password")] > 0


def test_tabbing_into_password_field_discards_the_whole_burst():
    proc, prov, out = make()
    user = type_text("my.long.username.at.the.bank\t")
    for e in user:
        proc.process(e)
    prov.set(password=True)                                           # focus moved with Tab
    feed(proc, type_text("s3cretpassw0rd\n", start_ns=user[-1].ts_ns + 150 * NS_PER_MS))
    assert out == []                                                  # username part is dropped too


def test_tab_and_enter_force_a_fresh_password_probe():
    proc, prov, _ = make()
    forced = []
    prov.script = lambda force: forced.append(force) or Context("other")
    feed(proc, type_text("ab\tcd\nef"))
    assert forced == [True, False, False, True, False, False, True, False]


def test_late_detection_still_discards_keys_typed_before_it():
    proc, prov, out = make()
    n = {"calls": 0}

    def late(force):                                                  # probe only notices at key 6
        n["calls"] += 1
        return Context("other", password=n["calls"] >= 6)

    prov.script = late
    feed(proc, type_text(LONG))
    assert out == []


def test_unknown_password_state_fails_closed_by_default():
    proc, prov, out = make()
    prov.set(password=None)
    feed(proc, type_text(LONG))
    assert out == []
    proc2, prov2, out2 = make(unknown_password_policy="allow")
    prov2.set(password=None)
    feed(proc2, type_text(LONG))
    assert len(out2) == 1


def test_typing_resumes_after_leaving_password_field():
    proc, prov, out = make()
    prov.set(password=True)
    a = type_text("hunter2hunter2hunter2")
    for e in a:
        proc.process(e)
    prov.set(password=False)
    feed(proc, type_text(LONG, start_ns=a[-1].ts_ns + 300 * NS_PER_MS))
    assert len(out) == 1 and len(out[0].events) == len(LONG)


def test_excluded_app_is_never_recorded():
    proc, prov, out = make()
    prov.set(excluded=True)
    feed(proc, type_text(LONG))
    assert out == []


# ------------------------------------------------------ pause / injected
def test_pause_drops_open_burst_and_ignores_events():
    proc, _, out = make()
    a = type_text(LONG)
    for e in a:
        proc.process(e)
    proc.pause()
    feed(proc, type_text(LONG, start_ns=a[-1].ts_ns + 100 * NS_PER_MS))
    assert out == []
    proc.resume()
    feed(proc, type_text(LONG, start_ns=100 * S))
    assert len(out) == 1


def test_injected_events_are_never_recorded_but_tag_bangla():
    proc, prov, out = make()
    prov.ime = "avro"
    ev = []
    for e in type_text(LONG):
        ev.append(e)
        if e.down:                                                    # Avro injects a Bengali char per key
            ev.append(RawKeyEvent(e.ts_ns + 1000, VK_PACKET, 0x0995, False, True, True))
            ev.append(RawKeyEvent(e.ts_ns + 2000, VK_PACKET, 0x0995, False, True, False))
    feed(proc, ev)
    assert len(out) == 1
    assert len(out[0].events) == len(LONG)
    assert out[0].layout == "bn-avro"


def test_english_burst_stays_en_and_system_bangla_layout_is_tagged():
    proc, prov, out = make()
    feed(proc, type_text(LONG))
    prov.set(layout="bn-system")
    feed(proc, type_text(LONG, start_ns=100 * S))
    assert [b.layout for b in out] == ["en", "bn-system"]
