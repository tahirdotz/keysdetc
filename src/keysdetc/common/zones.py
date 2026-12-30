"""Key -> coarse zone mapping.

This is the ONLY place a key identity (virtual-key / scan code) is looked at
for recording purposes. The result is one of 15 zone ids; the key identity is
never stored or transmitted.

Letters are mapped by *physical position* (PC scan code set 1), so the zone is
"which hand, which row" regardless of the active layout (QWERTY, Bangla, ...).
"""
from __future__ import annotations

from enum import IntEnum


class Zone(IntEnum):
    L_TOP = 0             # q w e r t
    L_HOME = 1            # a s d f g
    L_BOTTOM = 2          # z x c v b
    R_TOP = 3             # y u i o p
    R_HOME = 4            # h j k l
    R_BOTTOM = 5          # n m
    DIGIT_TOP = 6         # 1..0 on the top row
    DIGIT_NUMPAD = 7      # numpad 0..9
    SPACE = 8
    BACKSPACE_DELETE = 9
    ENTER = 10
    SHIFT_L = 11
    SHIFT_R = 12
    MODIFIER_OTHER = 13   # CapsLock / NumLock / ScrollLock (Ctrl/Alt/Win are never recorded)
    PUNCT_OTHER = 14      # punctuation, Tab, arrows, F-keys, everything else


N_ZONES = len(Zone)
ZONE_NAMES = [z.name for z in Zone]

CATEGORIES = ["code_db", "ai_chat", "messaging", "office", "cbs", "browser_other", "other"]
DEFAULT_CATEGORY = "other"

# --- Windows virtual-key codes used by the agent -------------------------
VK_BACK, VK_TAB, VK_RETURN, VK_SHIFT = 0x08, 0x09, 0x0D, 0x10
VK_CONTROL, VK_MENU, VK_CAPITAL, VK_SPACE = 0x11, 0x12, 0x14, 0x20
VK_INSERT, VK_DELETE = 0x2D, 0x2E
VK_LWIN, VK_RWIN = 0x5B, 0x5C
VK_NUMPAD0, VK_NUMPAD9 = 0x60, 0x69
VK_NUMLOCK, VK_SCROLL = 0x90, 0x91
VK_LSHIFT, VK_RSHIFT, VK_LCONTROL, VK_RCONTROL, VK_LMENU, VK_RMENU = 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5
VK_PACKET = 0xE7

SHIFT_VKS = frozenset({VK_SHIFT, VK_LSHIFT, VK_RSHIFT})
# Holding any of these turns the next key into a shortcut -> dropped.
COMBO_MOD_VKS = frozenset(
    {VK_CONTROL, VK_LCONTROL, VK_RCONTROL, VK_MENU, VK_LMENU, VK_RMENU, VK_LWIN, VK_RWIN}
)
_LOCK_VKS = frozenset({VK_CAPITAL, VK_NUMLOCK, VK_SCROLL})

# --- scan code (set 1, non-extended) -> zone ------------------------------
_SCAN_ZONE: dict[int, Zone] = {}
for _first, _last, _zone in (
    (0x10, 0x14, Zone.L_TOP),      # q w e r t
    (0x15, 0x19, Zone.R_TOP),      # y u i o p
    (0x1E, 0x22, Zone.L_HOME),     # a s d f g
    (0x23, 0x26, Zone.R_HOME),     # h j k l
    (0x2C, 0x30, Zone.L_BOTTOM),   # z x c v b
    (0x31, 0x32, Zone.R_BOTTOM),   # n m
    (0x02, 0x0B, Zone.DIGIT_TOP),  # 1 .. 0
):
    for _sc in range(_first, _last + 1):
        _SCAN_ZONE[_sc] = _zone

# Fallback when a driver reports scan code 0: use the VK with a QWERTY layout.
_VK_LETTER_ZONE: dict[int, Zone] = {}
for _letters, _zone in (
    ("QWERT", Zone.L_TOP), ("ASDFG", Zone.L_HOME), ("ZXCVB", Zone.L_BOTTOM),
    ("YUIOP", Zone.R_TOP), ("HJKL", Zone.R_HOME), ("NM", Zone.R_BOTTOM),
):
    for _ch in _letters:
        _VK_LETTER_ZONE[ord(_ch)] = _zone

SCAN_RSHIFT = 0x36


def zone_for(vk: int, scan: int, extended: bool = False) -> Zone:
    """Map one key to its zone. Total: every input returns some zone."""
    if vk == VK_LSHIFT:
        return Zone.SHIFT_L
    if vk == VK_RSHIFT:
        return Zone.SHIFT_R
    if vk == VK_SHIFT:
        return Zone.SHIFT_R if scan == SCAN_RSHIFT else Zone.SHIFT_L
    if vk in (VK_BACK, VK_DELETE):
        return Zone.BACKSPACE_DELETE
    if vk == VK_RETURN:
        return Zone.ENTER
    if vk == VK_SPACE:
        return Zone.SPACE
    if VK_NUMPAD0 <= vk <= VK_NUMPAD9:
        return Zone.DIGIT_NUMPAD
    if vk in COMBO_MOD_VKS or vk in _LOCK_VKS:
        return Zone.MODIFIER_OTHER
    if not extended:
        z = _SCAN_ZONE.get(scan)
        if z is not None:
            return z
    if scan == 0:
        z = _VK_LETTER_ZONE.get(vk)
        if z is not None:
            return z
        if 0x30 <= vk <= 0x39:
            return Zone.DIGIT_TOP
    return Zone.PUNCT_OTHER
