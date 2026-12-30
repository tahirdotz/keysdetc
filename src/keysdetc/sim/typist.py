"""Turn text into realistic raw key events (US QWERTY) for tests and simulation.

This is the only module that knows characters; it sits on the *input* side of
the pipeline, standing in for a human at a keyboard.
"""
from __future__ import annotations

import random
from typing import Iterable, Optional

from ..agent.pipeline import NS_PER_MS, Context, RawKeyEvent
from ..common.zones import VK_BACK, VK_LSHIFT, VK_RETURN, VK_RSHIFT, VK_SPACE, VK_TAB

_KEYS: dict[str, tuple[int, int]] = {}      # char -> (vk, scan)
for _row, _first in (("qwertyuiop", 0x10), ("asdfghjkl", 0x1E), ("zxcvbnm", 0x2C)):
    for _i, _c in enumerate(_row):
        _KEYS[_c] = (ord(_c.upper()), _first + _i)
for _i, _c in enumerate("1234567890"):
    _KEYS[_c] = (ord(_c), 0x02 + _i)
_KEYS.update({" ": (VK_SPACE, 0x39), "\n": (VK_RETURN, 0x1C), "\t": (VK_TAB, 0x0F), "\b": (VK_BACK, 0x0E),
              ",": (0xBC, 0x33), ".": (0xBE, 0x34), "/": (0xBF, 0x35), ";": (0xBA, 0x27),
              "'": (0xDE, 0x28), "-": (0xBD, 0x0C), "=": (0xBB, 0x0D)})
_SHIFTED = {"?": "/", ":": ";", '"': "'", "_": "-", "+": "=", "!": "1", "@": "2", "#": "3",
            "$": "4", "%": "5", "(": "9", ")": "0", "<": ",", ">": "."}
_LEFT_SCANS = set(range(0x10, 0x15)) | set(range(0x1E, 0x23)) | set(range(0x2C, 0x31)) | set(range(0x02, 0x07))


def key_for(ch: str) -> Optional[tuple[int, int, bool]]:
    """char -> (vk, scan, needs_shift) or None if not typeable here."""
    shift = False
    if ch in _SHIFTED:
        ch, shift = _SHIFTED[ch], True
    elif ch.isalpha() and ch.isupper():
        ch, shift = ch.lower(), True
    k = _KEYS.get(ch)
    return (k[0], k[1], shift) if k else None


def type_text(
    text: str,
    *,
    start_ns: int = 0,
    rng: Optional[random.Random] = None,
    dwell_ms: tuple[float, float] = (95.0, 20.0),
    flight_ms: tuple[float, float] = (150.0, 45.0),
) -> list[RawKeyEvent]:
    """Key-down/up events, sorted by time, with overlapping (rollover) keys."""
    rng = rng or random.Random(0)
    ev: list[RawKeyEvent] = []
    t = start_ns
    released: dict[int, int] = {}

    def press(vk: int, scan: int, down_at: int, hold_ms: float) -> None:
        ev.append(RawKeyEvent(down_at, vk, scan, False, False, True))
        ev.append(RawKeyEvent(down_at + int(hold_ms * NS_PER_MS), vk, scan, False, False, False))

    for ch in text:
        k = key_for(ch)
        if k is None:
            continue
        vk, scan, shift = k
        t += int(max(25.0, rng.gauss(*flight_ms)) * NS_PER_MS)
        t = max(t, released.get(scan, 0) + 20 * NS_PER_MS)   # a key cannot go down again before it came up
        hold = max(30.0, rng.gauss(*dwell_ms))
        released[scan] = t + int(hold * NS_PER_MS)
        if shift:   # opposite-hand shift, pressed a little earlier, released a little later
            svk, sscan = (VK_RSHIFT, 0x36) if scan in _LEFT_SCANS else (VK_LSHIFT, 0x2A)
            press(svk, sscan, t - 60 * NS_PER_MS, hold + 110)
        press(vk, scan, t, hold)
    ev.sort(key=lambda e: e.ts_ns)
    return ev


def combo(mod_vk: int, mod_scan: int, vk: int, scan: int, at_ns: int) -> list[RawKeyEvent]:
    """A shortcut such as Ctrl+V."""
    ms = NS_PER_MS
    return [RawKeyEvent(at_ns, mod_vk, mod_scan, False, False, True),
            RawKeyEvent(at_ns + 80 * ms, vk, scan, False, False, True),
            RawKeyEvent(at_ns + 160 * ms, vk, scan, False, False, False),
            RawKeyEvent(at_ns + 220 * ms, mod_vk, mod_scan, False, False, False)]


class FakeProvider:
    """Scriptable ContextProvider for tests / simulation."""

    def __init__(self, category: str = "other", layout: str = "en") -> None:
        self.ctx = Context(category, layout, False, False)
        self.ime: Optional[str] = None
        self.probes = 0
        self.script = None          # optional callable(force) -> Context

    def set(self, **kw) -> None:
        d = {"category": self.ctx.category, "layout": self.ctx.layout,
             "password": self.ctx.password, "excluded": self.ctx.excluded, **kw}
        self.ctx = Context(**d)

    def get(self, force_probe: bool) -> Context:
        self.probes += force_probe
        return self.script(force_probe) if self.script else self.ctx

    def ime_hint(self) -> Optional[str]:
        return self.ime


def feed(processor, events: Iterable[RawKeyEvent]) -> None:
    last = 0
    for e in events:
        processor.process(e)
        last = e.ts_ns
    processor.tick(last + 10_000 * NS_PER_MS)
