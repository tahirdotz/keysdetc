"""Raw key events -> filtered, zone-mapped, burst-segmented keystrokes.

Pure Python, no OS calls: the Windows hook feeds RawKeyEvent objects in, a
ContextProvider answers "which category / is this a password field", and
completed bursts come out through a callback. Everything here is unit-tested.

Key identities (vk / scan) exist only inside RawKeyEvent objects and the
`_held` bookkeeping dict; a Burst carries nothing but timings and zone ids.
"""
from __future__ import annotations

import uuid
from collections import Counter
from dataclasses import dataclass, field
from typing import Callable, Optional, Protocol

from ..common.zones import (
    COMBO_MOD_VKS, SHIFT_VKS, VK_INSERT, VK_PACKET, VK_RETURN, VK_TAB, zone_for,
)

NS_PER_MS = 1_000_000
BENGALI_BLOCK = range(0x0980, 0x0A00)


@dataclass(slots=True)
class RawKeyEvent:
    ts_ns: int          # time.perf_counter_ns() taken inside the hook callback
    vk: int
    scan: int           # for injected VK_PACKET events this is the UTF-16 unit
    extended: bool
    injected: bool
    down: bool


@dataclass(frozen=True, slots=True)
class Context:
    category: str
    layout: str = "en"                 # "en" | "bn-system" | "other"
    password: Optional[bool] = False   # None = could not determine
    excluded: bool = False             # excluded process / sensitive window title


class ContextProvider(Protocol):
    def get(self, force_probe: bool) -> Context: ...
    def ime_hint(self) -> Optional[str]: ...   # "avro" | "bijoy" | None


@dataclass(slots=True)
class Burst:
    burst_id: str
    category: str
    layout: str
    started_at_ns: int                      # unix epoch ns of first key-down
    events: list[tuple[int, int, int]]      # (t_down_ns, t_up_ns, zone), epoch ns, sorted


@dataclass
class _Open:
    category: str
    layout: str
    keys: list = field(default_factory=list)   # [t_down, t_up|None, zone]
    last_down: int = 0
    injected: int = 0
    injected_bn: int = 0


class KeystrokeProcessor:
    """Single-threaded state machine. Call process() per event and tick() when idle."""

    def __init__(
        self,
        provider: ContextProvider,
        on_burst: Callable[[Burst], None],
        *,
        gap_ms: int = 1500,
        min_keys: int = 15,
        unknown_password_policy: str = "drop",   # "drop" | "allow"
        epoch_offset_ns: int = 0,                # epoch_ns = perf_ns + offset
        stale_key_ms: int = 2000,
        stale_mod_ms: int = 5000,
    ) -> None:
        self._provider = provider
        self._on_burst = on_burst
        self._gap = gap_ms * NS_PER_MS
        self._min_keys = min_keys
        self._drop_unknown = unknown_password_policy != "allow"
        self._offset = epoch_offset_ns
        self._stale_key = stale_key_ms * NS_PER_MS
        self._stale_mod = stale_mod_ms * NS_PER_MS
        self._held: dict[tuple, list] = {}     # key -> [last_seen_ts, record|None]
        self._mods: dict[tuple, int] = {}      # held Ctrl/Alt/Win -> last_seen_ts
        self._cur: Optional[_Open] = None
        self._force_probe = True
        self.paused = False
        self.counters: Counter = Counter()     # (category, metric) -> n

    # ------------------------------------------------------------------ API
    def process(self, ev: RawKeyEvent) -> None:
        if self.paused:
            return
        if ev.injected:
            # Never recorded. Only used to notice an IME (Avro/Bijoy) emitting Bangla.
            if ev.down and self._cur is not None:
                self._cur.injected += 1
                if ev.vk == VK_PACKET and ev.scan in BENGALI_BLOCK:
                    self._cur.injected_bn += 1
            return

        key = (ev.vk, ev.scan, ev.extended)

        if ev.vk in COMBO_MOD_VKS:             # Ctrl / Alt / Win: never recorded
            if ev.down:
                self._mods[key] = ev.ts_ns
            else:
                self._mods.pop(key, None)
            return

        if not ev.down:
            ent = self._held.pop(key, None)
            if ent is not None and ent[1] is not None and ev.ts_ns >= ent[1][0]:
                ent[1][1] = ev.ts_ns
            return

        ent = self._held.get(key)
        if ent is not None and ev.ts_ns - ent[0] < self._stale_key:
            ent[0] = ev.ts_ns                  # auto-repeat of a held key
            return

        self._expire_mods(ev.ts_ns)
        if self._mods or (ev.vk == VK_INSERT and self._shift_held(ev.ts_ns)):
            # Shortcut or paste (Ctrl+V, Shift+Insert, Alt+..., Win+...).
            self._held[key] = [ev.ts_ns, None]
            self._count("dropped_shortcut")
            self._seal()
            return

        force = self._cur is None or self._force_probe
        self._force_probe = ev.vk in (VK_TAB, VK_RETURN)   # focus probably moves
        ctx = self._provider.get(force)

        reason = None
        if ctx.excluded:
            reason = "dropped_excluded"
        elif ctx.password is True and self._drop_unknown:
            reason = "dropped_password"
        elif ctx.password is None and self._drop_unknown:
            reason = "dropped_password_unknown"
        if reason:
            # Fail closed: throw away the whole open burst, it may already
            # contain keys typed into the sensitive field before detection.
            self._held[key] = [ev.ts_ns, None]
            self._count(reason, ctx.category)
            self._discard()
            self._force_probe = True
            return

        cur = self._cur
        if cur is not None and (
            ctx.category != cur.category
            or ctx.layout != cur.layout
            or ev.ts_ns - cur.last_down > self._gap
        ):
            self._seal()
            cur = None
        if cur is None:
            cur = self._cur = _Open(ctx.category, ctx.layout)
        rec = [ev.ts_ns, None, int(zone_for(ev.vk, ev.scan, ev.extended))]
        cur.keys.append(rec)
        cur.last_down = ev.ts_ns
        self._held[key] = [ev.ts_ns, rec]

    def tick(self, now_ns: int) -> None:
        """Call periodically; seals a burst once the gap has elapsed."""
        if self._cur is not None and now_ns - self._cur.last_down > self._gap:
            self._seal()
        for k in [k for k, e in self._held.items() if now_ns - e[0] > self._stale_key]:
            del self._held[k]

    def pause(self) -> None:
        self.paused = True
        self.reset()

    def resume(self) -> None:
        self.reset()
        self.paused = False

    def reset(self) -> None:
        self._cur = None
        self._held.clear()
        self._mods.clear()
        self._force_probe = True

    def flush(self) -> None:
        self._seal()

    # ------------------------------------------------------------ internals
    def _count(self, metric: str, category: Optional[str] = None, n: int = 1) -> None:
        if category is None:
            category = self._cur.category if self._cur else "-"
        self.counters[(category, metric)] += n

    def _expire_mods(self, now: int) -> None:
        # A missed key-up (lock screen, UAC prompt) must not block recording forever.
        for k in [k for k, t in self._mods.items() if now - t > self._stale_mod]:
            del self._mods[k]

    def _shift_held(self, now: int) -> bool:
        return any(k[0] in SHIFT_VKS and now - e[0] < self._stale_key for k, e in self._held.items())

    def _discard(self) -> None:
        self._cur = None

    def _seal(self) -> None:
        cur, self._cur = self._cur, None
        if cur is None:
            return
        # Keys still held at seal time have dwell > gap (or were cut by a shortcut): drop.
        keys = [k for k in cur.keys if k[1] is not None]
        if len(keys) < self._min_keys:
            self._count("dropped_short_burst", cur.category)
            return
        keys.sort(key=lambda k: k[0])
        layout = cur.layout
        if layout == "en":
            hint = self._provider.ime_hint()
            if cur.injected_bn > 0:
                layout = f"bn-{hint or 'ime'}"
            elif hint == "bijoy" and cur.injected * 2 >= len(keys):
                layout = "bn-bijoy"            # Bijoy ANSI mode: re-injects non-Unicode keys
        off = self._offset
        burst = Burst(
            burst_id=str(uuid.uuid4()),
            category=cur.category,
            layout=layout,
            started_at_ns=keys[0][0] + off,
            events=[(d + off, u + off, z) for d, u, z in keys],
        )
        self.counters[(cur.category, "bursts")] += 1
        self.counters[(cur.category, "keys")] += len(keys)
        self._on_burst(burst)
