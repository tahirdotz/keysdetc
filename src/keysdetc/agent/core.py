"""Worker thread: hook queue -> processor -> privatizer -> encrypted store."""
from __future__ import annotations

import queue
import threading
import time
from collections import Counter

from .config import AgentConfig
from .pipeline import ContextProvider, KeystrokeProcessor, RawKeyEvent
from .privacy import Privatizer
from .store import Store

WM_KEYDOWN, WM_SYSKEYDOWN = 0x0100, 0x0104
LLKHF_EXTENDED, LLKHF_INJECTED = 0x01, 0x10


class AgentCore:
    def __init__(self, cfg: AgentConfig, store: Store, provider: ContextProvider) -> None:
        self.cfg = cfg
        self.store = store
        self.queue: queue.SimpleQueue = queue.SimpleQueue()
        self.recording = True     # read by the hook callback; False = events are not even queued
        self.privatizer = Privatizer(store.add, fmt=cfg.event_format, chunk_min=cfg.chunk_min_records)
        self.processor = KeystrokeProcessor(
            provider, self.privatizer.add,
            gap_ms=cfg.burst_gap_ms, min_keys=cfg.min_burst_keys,
            unknown_password_policy=cfg.unknown_password_policy,
            epoch_offset_ns=time.time_ns() - time.perf_counter_ns(),
        )
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="keysdetc-worker", daemon=True)

    # called from the hook thread: must stay tiny
    def push(self, ts_ns: int, vk: int, scan: int, flags: int, wparam: int) -> None:
        self.queue.put((ts_ns, vk, scan, flags, wparam))

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self.queue.put(("stop",))
        self._thread.join(timeout=5)

    def set_paused(self, paused: bool) -> None:
        self.recording = not paused
        self.queue.put(("pause" if paused else "resume",))

    def wipe(self) -> None:
        done = threading.Event()
        self.queue.put(("wipe", done))
        done.wait(10)

    def _flush_stats(self) -> None:
        c = self.processor.counters
        if c:
            self.store.add_stats(dict(c))
            c.clear()

    def _run(self) -> None:
        proc = self.processor
        while True:
            try:
                item = self.queue.get(timeout=0.5)
            except queue.Empty:
                proc.tick(time.perf_counter_ns())
                self._flush_stats()
                continue
            if len(item) == 5:
                ts, vk, scan, flags, wparam = item
                proc.process(RawKeyEvent(
                    ts, vk, scan, bool(flags & LLKHF_EXTENDED), bool(flags & LLKHF_INJECTED),
                    wparam in (WM_KEYDOWN, WM_SYSKEYDOWN),
                ))
                continue
            cmd = item[0]
            if cmd == "pause":
                proc.pause()
            elif cmd == "resume":
                proc.resume()
            elif cmd == "wipe":
                proc.reset()
                proc.counters.clear()
                self.privatizer.clear()
                self.store.wipe_data()
                item[1].set()
            elif cmd == "stop":
                proc.flush()
                self._flush_stats()
                return


def format_status(store: Store, pending_keys: int = 0) -> str:
    """Human-readable counters for the tray 'Status' item and the CLI."""
    by_cat: dict[str, Counter] = {}
    for (cat, metric), v in store.stats().items():
        by_cat.setdefault(cat, Counter())[metric] = v
    lines = [f"{'category':<15}{'keys':>9}{'bursts':>8}   not recorded (events)"]
    for cat in sorted(by_cat):
        c = by_cat[cat]
        drops = ", ".join(f"{m[8:]}={n}" for m, n in sorted(c.items()) if m.startswith("dropped_"))
        lines.append(f"{cat:<15}{c['keys']:>9}{c['bursts']:>8}   {drops}")
    lines.append("")
    lines.append(f"chunks waiting for upload: {store.count()}   keys in open pools: {pending_keys}")
    return "\n".join(lines)
