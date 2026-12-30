"""WH_KEYBOARD_LL hook on a dedicated thread with its own message loop.

The callback does three things: read the clock, copy five integers into a
queue, call the next hook. It never blocks, never modifies and never swallows
an event.
"""
from __future__ import annotations

import ctypes
import threading
import time
from ctypes import wintypes
from typing import Callable

WH_KEYBOARD_LL = 13
WM_QUIT, WM_TIMER = 0x0012, 0x0113
LRESULT = ctypes.c_ssize_t
ULONG_PTR = ctypes.c_size_t


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD),
                ("flags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
_user32.SetWindowsHookExW.restype = wintypes.HHOOK
_user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
_user32.CallNextHookEx.restype = LRESULT
_user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
_user32.UnhookWindowsHookEx.restype = wintypes.BOOL
_user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
_user32.GetMessageW.restype = ctypes.c_int
_user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
_user32.SetTimer.argtypes = [wintypes.HWND, ctypes.c_size_t, wintypes.UINT, ctypes.c_void_p]
_user32.SetTimer.restype = ctypes.c_size_t
_kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
_kernel32.GetModuleHandleW.restype = wintypes.HMODULE
_kernel32.GetCurrentThreadId.restype = wintypes.DWORD


class KeyboardHook:
    """push(ts_ns, vk, scan, flags, wparam) is called for every key event while is_recording()."""

    def __init__(self, push: Callable, is_recording: Callable[[], bool],
                 rehook_interval_s: int = 0, measure: bool = False) -> None:
        self._push = push
        self._is_recording = is_recording
        self._rehook_ms = int(rehook_interval_s * 1000)
        self._thread = threading.Thread(target=self._run, name="keysdetc-hook", daemon=True)
        self._tid = 0
        self._hook = None
        self._ready = threading.Event()
        self.error: str = ""
        # callback cost, only filled in diagnose mode
        self.cb_count = 0
        self.cb_total_ns = 0
        self.cb_max_ns = 0

        perf = time.perf_counter_ns
        call_next = _user32.CallNextHookEx
        cast, ptr = ctypes.cast, ctypes.POINTER(KBDLLHOOKSTRUCT)

        def proc(n_code, w_param, l_param):
            if n_code == 0 and is_recording():
                ts = perf()
                k = cast(l_param, ptr).contents
                push(ts, k.vkCode, k.scanCode, k.flags, w_param)
                if measure:
                    d = perf() - ts
                    self.cb_count += 1
                    self.cb_total_ns += d
                    if d > self.cb_max_ns:
                        self.cb_max_ns = d
            return call_next(None, n_code, w_param, l_param)

        self._proc = HOOKPROC(proc)   # keep a reference: must outlive the hook

    def start(self) -> None:
        self._thread.start()
        self._ready.wait(5)
        if self.error:
            raise OSError(self.error)

    def stop(self) -> None:
        if self._tid:
            _user32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)
            self._thread.join(timeout=3)

    def _install(self) -> bool:
        self._hook = _user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._proc, _kernel32.GetModuleHandleW(None), 0)
        if not self._hook:
            self.error = f"SetWindowsHookEx failed: {ctypes.WinError(ctypes.get_last_error())}"
        return bool(self._hook)

    def _run(self) -> None:
        self._tid = _kernel32.GetCurrentThreadId()
        ok = self._install()
        self._ready.set()
        if not ok:
            return
        if self._rehook_ms:
            _user32.SetTimer(None, 0, self._rehook_ms, None)
        msg = wintypes.MSG()
        while _user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_TIMER:
                # Hooks are called newest-first. IMEs such as Avro swallow the
                # physical key in their own hook; re-installing keeps us ahead.
                old = self._hook
                if self._install():
                    _user32.UnhookWindowsHookEx(old)
                else:
                    self._hook, self.error = old, ""
        if self._hook:
            _user32.UnhookWindowsHookEx(self._hook)
