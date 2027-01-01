"""Smoke-test the Windows-only layer of the agent without recording anyone's typing.

    .venv-win\\Scripts\\python scripts\\windows_smoke.py

Checks, in order:
  1. DPAPI wraps and unwraps a secret for this Windows user.
  2. The encrypted buffer creates a DPAPI-wrapped key.bin and round-trips a chunk.
  3. The foreground-window / layout / password-field probe answers (category only).
  4. The low-level keyboard hook installs, sees events and uninstalls.

Step 4 injects three presses of F24, a key with no default action, and counts only
those. Every other key event that reaches the hook during the test is ignored and
nothing is stored. Exit code 0 means every check passed.
"""
from __future__ import annotations

import ctypes
import os
import sys
import tempfile
import time
from ctypes import wintypes
from pathlib import Path

if sys.platform != "win32":
    sys.exit("windows_smoke.py runs on Windows only.")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from keysdetc.agent.categories import Categorizer          # noqa: E402
from keysdetc.agent.store import Store                     # noqa: E402
from keysdetc.agent.win import dpapi                       # noqa: E402
from keysdetc.agent.win.context import WinContextProvider  # noqa: E402
from keysdetc.agent.win.hook import KeyboardHook           # noqa: E402

VK_F24 = 0x87
LLKHF_INJECTED = 0x10
KEYEVENTF_KEYUP = 0x0002
INPUT_KEYBOARD = 1

results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  ({detail})" if detail else ""), flush=True)


# ---------------------------------------------------------------- 1. DPAPI
secret = os.urandom(32)
wrapped = dpapi.protect(secret)
check("DPAPI protect/unprotect round trip", dpapi.unprotect(wrapped) == secret and wrapped != secret,
      f"{len(secret)} bytes -> {len(wrapped)} byte blob")

# ------------------------------------------------------ 2. encrypted buffer
with tempfile.TemporaryDirectory() as folder:
    store = Store(Path(folder))
    chunk = {"format": "bag", "burst_id": "smoke-1", "category": "office", "layout": "en",
             "started_at_ns": 0, "n_keys": 3, "events": [[1, 4, 90_000_000, 150_000_000]] * 2}
    store.add(chunk)
    back = store.peek(1)
    key_file = (Path(folder) / "key.bin").read_bytes()
    raw_db = (Path(folder) / "buffer.db").read_bytes()
    store.close()
    check("Store round-trips a chunk", back == [chunk])
    check("key.bin is DPAPI-wrapped, not a raw 32-byte key", len(key_file) > 32,
          f"{len(key_file)} bytes on disk")
    check("chunk payload is not stored in clear text", b"office" not in raw_db)

# ------------------------------------------- 3. foreground / password probe
provider = WinContextProvider(Categorizer.load(None))
t0 = time.perf_counter()
ctx = provider.get(True)
ms = (time.perf_counter() - t0) * 1000
pw = {True: "yes", False: "no", None: "unknown"}[ctx.password]
check("Context probe answers", ctx.category != "", f"category={ctx.category} excluded={ctx.excluded} "
      f"layout={ctx.layout} password_field={pw} took {ms:.0f} ms")
check("UI Automation password probe is available", provider._probe._failed is False,
      "comtypes loaded" if not provider._probe._failed else "comtypes missing")


# ------------------------------------------------------------ 4. the hook
class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _U(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wintypes.UINT

seen = {"down": 0, "up": 0, "injected_flag": 0}


def push(ts, vk, scan, flags, wparam):          # counts F24 only, keeps nothing
    if vk != VK_F24:
        return
    seen["down" if wparam in (0x100, 0x104) else "up"] += 1
    seen["injected_flag"] += bool(flags & LLKHF_INJECTED)


hook = KeyboardHook(push, lambda: True, rehook_interval_s=0, measure=True)
try:
    hook.start()
    check("SetWindowsHookEx(WH_KEYBOARD_LL) installs", True)
except OSError as e:
    check("SetWindowsHookEx(WH_KEYBOARD_LL) installs", False, str(e))
else:
    presses = []
    for _ in range(3):
        presses.append(INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=VK_F24)))
        presses.append(INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=VK_F24, dwFlags=KEYEVENTF_KEYUP)))
    arr = (INPUT * len(presses))(*presses)
    sent = user32.SendInput(len(presses), arr, ctypes.sizeof(INPUT))
    deadline = time.time() + 3
    while time.time() < deadline and seen["down"] + seen["up"] < 6:
        time.sleep(0.05)
    hook.stop()
    avg_us = hook.cb_total_ns / hook.cb_count / 1000 if hook.cb_count else 0.0
    check("Hook callback sees injected F24 down/up events", seen["down"] == 3 and seen["up"] == 3,
          f"sent={sent} down={seen['down']} up={seen['up']}")
    check("Injected events carry LLKHF_INJECTED (so the agent drops them)", seen["injected_flag"] == 6)
    check("Hook callback is fast (Windows drops hooks slower than ~300 ms)", hook.cb_max_ns < 50_000_000,
          f"avg {avg_us:.1f} us, max {hook.cb_max_ns / 1000:.1f} us over {hook.cb_count} events")
    check("Hook thread exits after stop()", not hook._thread.is_alive())

failed = [name for name, ok, _ in results if not ok]
print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
sys.exit(1 if failed else 0)
