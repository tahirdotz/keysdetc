import pytest

from keysdetc.common.zones import (
    N_ZONES, VK_BACK, VK_CAPITAL, VK_DELETE, VK_LSHIFT, VK_RETURN, VK_RSHIFT, VK_SPACE, Zone, zone_for,
)
from keysdetc.sim.typist import key_for


def z(ch):
    vk, scan, _ = key_for(ch)
    return zone_for(vk, scan)


@pytest.mark.parametrize("letters,zone", [
    ("qwert", Zone.L_TOP), ("asdfg", Zone.L_HOME), ("zxcvb", Zone.L_BOTTOM),
    ("yuiop", Zone.R_TOP), ("hjkl", Zone.R_HOME), ("nm", Zone.R_BOTTOM),
    ("1234567890", Zone.DIGIT_TOP), (",./;'-=", Zone.PUNCT_OTHER),
])
def test_letter_digit_and_punct_zones(letters, zone):
    assert {z(c) for c in letters} == {zone}


def test_every_letter_has_a_zone_and_every_letter_zone_holds_several_keys():
    by_zone = {}
    for c in "abcdefghijklmnopqrstuvwxyz":
        by_zone.setdefault(z(c), []).append(c)
    assert len(by_zone) == 6
    assert min(len(v) for v in by_zone.values()) >= 2      # no zone identifies a single letter


def test_special_keys():
    assert zone_for(VK_SPACE, 0x39) == Zone.SPACE
    assert zone_for(VK_BACK, 0x0E) == Zone.BACKSPACE_DELETE
    assert zone_for(VK_DELETE, 0x53, extended=True) == Zone.BACKSPACE_DELETE
    assert zone_for(VK_RETURN, 0x1C) == Zone.ENTER
    assert zone_for(VK_RETURN, 0x1C, extended=True) == Zone.ENTER       # numpad Enter
    assert zone_for(VK_LSHIFT, 0x2A) == Zone.SHIFT_L
    assert zone_for(VK_RSHIFT, 0x36) == Zone.SHIFT_R
    assert zone_for(VK_CAPITAL, 0x3A) == Zone.MODIFIER_OTHER
    assert zone_for(0x64, 0x4B) == Zone.DIGIT_NUMPAD                    # numpad 4
    assert zone_for(0x25, 0x4B, extended=True) == Zone.PUNCT_OTHER      # left arrow shares scan 0x4B
    assert zone_for(0x70, 0x3B) == Zone.PUNCT_OTHER                     # F1


def test_layout_independent_by_physical_position():
    # Dvorak: the key at QWERTY 'q' position sends VK_OEM_7 ('), still left-top.
    assert zone_for(0xDE, 0x10) == Zone.L_TOP


def test_vk_fallback_when_scan_code_missing():
    assert zone_for(ord("A"), 0) == Zone.L_HOME
    assert zone_for(ord("7"), 0) == Zone.DIGIT_TOP


def test_total_function():
    for vk in range(256):
        for scan in (0, 0x10, 0x39, 0x7F):
            assert 0 <= int(zone_for(vk, scan)) < N_ZONES
