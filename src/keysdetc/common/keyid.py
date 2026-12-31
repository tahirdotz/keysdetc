"""Stable pseudonymous key identity, layout independent.

A key is identified by its PHYSICAL position (PC scan code set 1), never by the
character it produces. Ids are small integers so the server stores SMALLINT, and
nothing downstream can recover text from an id without also knowing the layout
and the typing order.

The table is frozen: ids must never be renumbered, or old and new data stop
being comparable. Unknown keys collapse to UNKNOWN_KEY.
"""
from __future__ import annotations

from .zones import (
    SCAN_RSHIFT, VK_BACK, VK_DELETE, VK_LSHIFT, VK_NUMPAD0, VK_NUMPAD9,
    VK_RETURN, VK_RSHIFT, VK_SHIFT, VK_SPACE,
)

UNKNOWN_KEY = 127
N_KEYS = 128

# --- fixed ids for keys the vk identifies unambiguously ----------------
_SPECIAL = {
    VK_LSHIFT: 0, VK_RSHIFT: 1, VK_SHIFT: 1,
    VK_BACK: 2, VK_DELETE: 3, VK_RETURN: 4, VK_SPACE: 5,
}
for _i in range(10):
    _SPECIAL[VK_NUMPAD0 + _i] = 6 + _i          # 6..15

# --- physical positions, scan code set 1, non-extended ---------------
_ROWS = (
    (0x02, 0x0D),   # 1..0 - =
    (0x0E, 0x0F),   # backspace tab
    (0x10, 0x1C),   # q..p [ ] enter
    (0x1E, 0x2B),   # a..l ; ' ` \ (0x2A is LShift, handled by _SPECIAL)
    (0x2C, 0x36),   # z..m , . / RShift
    (0x37, 0x3A),   # numpad* LAlt space CapsLock
    (0x3B, 0x44),   # F1..F10
    (0x45, 0x53),   # NumLock ScrollLock numpad block
    (0x57, 0x58),   # F11 F12
)
_SCAN_KEY: dict[int, int] = {}
_n = 16
for _first, _last in _ROWS:
    for _sc in range(_first, _last + 1):
        if _sc not in _SCAN_KEY:
            _SCAN_KEY[_sc] = _n
            _n += 1
del _n

# extended keys (arrows, numpad enter, RCtrl) get their own band
_EXT_KEY: dict[int, int] = {}
_n = 74
for _sc in (0x1C, 0x1D, 0x35, 0x38, 0x47, 0x48, 0x49, 0x4B, 0x4D, 0x4F, 0x50, 0x51, 0x52, 0x53):
    _EXT_KEY[_sc] = _n
    _n += 1
del _n


def key_id(vk: int, scan: int, extended: bool = False) -> int:
    """One physical key -> a stable id in 0..127. Total: never raises."""
    special = _SPECIAL.get(vk)
    if special is not None:
        if vk == VK_SHIFT:                       # generic shift: disambiguate by scan
            return 1 if scan == SCAN_RSHIFT else 0
        return special
    if extended:
        return _EXT_KEY.get(scan, UNKNOWN_KEY)
    return _SCAN_KEY.get(scan, UNKNOWN_KEY)
