"""Foreground app, keyboard layout and password-field detection on Windows.

Runs on the worker thread only (never in the hook callback).
The window title is read into a local variable, matched against the rules and
dropped; only the resulting category string leaves this module.
"""
from __future__ import annotations

import ctypes
import logging
import os
import time
from ctypes import wintypes
from typing import Optional

import psutil

from ..categories import Categorizer
from ..pipeline import Context

log = logging.getLogger("keysdetc.context")

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.GetForegroundWindow.restype = wintypes.HWND
_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_user32.GetWindowThreadProcessId.restype = wintypes.DWORD
_user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_user32.GetKeyboardLayout.argtypes = [wintypes.DWORD]
_user32.GetKeyboardLayout.restype = wintypes.HKL

LANG_ENGLISH, LANG_BENGALI = 0x09, 0x45
SLOW_PROBE_S = 1.0


class PasswordProbe:
    """UI Automation: is the focused element a password field? True / False / None (unknown)."""

    def __init__(self) -> None:
        self._uia = None
        self._failed = False

    def _init(self) -> None:
        import comtypes
        import comtypes.client
        try:
            comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        except OSError:
            pass   # already initialised on this thread
        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen.UIAutomationClient import CUIAutomation, IUIAutomation
        self._uia = comtypes.client.CreateObject(CUIAutomation, interface=IUIAutomation)

    def __call__(self) -> Optional[bool]:
        if self._failed:
            return None
        try:
            if self._uia is None:
                self._init()
            t0 = time.perf_counter()
            el = self._uia.GetFocusedElement()
            if el is None:
                return None
            is_pw = bool(el.CurrentIsPassword)
            if time.perf_counter() - t0 > SLOW_PROBE_S:
                return None      # answer is too old to trust
            return is_pw
        except ImportError:
            log.error("comtypes missing - password fields cannot be detected")
            self._failed = True
            return None
        except Exception as e:   # COMError: app busy, element vanished, access denied ...
            log.debug("UIA probe failed: %r", e)
            return None


class WinContextProvider:
    def __init__(self, categorizer: Categorizer, probe_interval_ms: int = 250) -> None:
        self._cat = categorizer
        self._interval = probe_interval_ms / 1000.0
        self._probe = PasswordProbe()
        self._own_pid = os.getpid()
        self._hwnd = None
        self._tid = 0
        self._proc_name = ""
        self._title = None
        self._class = ("other", False)
        self._password: Optional[bool] = None
        self._last_probe = 0.0
        self._buf = ctypes.create_unicode_buffer(512)
        self._ime: Optional[str] = None
        self._ime_checked = 0.0
        self.last_probe_ms = 0.0
        self.last_process = ""        # diagnose mode only; never stored

    def get(self, force_probe: bool) -> Context:
        hwnd = _user32.GetForegroundWindow()
        changed = hwnd != self._hwnd
        if changed:
            self._hwnd = hwnd
            pid = wintypes.DWORD(0)
            self._tid = _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid)) if hwnd else 0
            try:
                self._proc_name = "" if pid.value == self._own_pid else psutil.Process(pid.value).name()
            except (psutil.Error, OSError):
                self._proc_name = ""
            self._title = None
            self.last_process = self._proc_name
        n = _user32.GetWindowTextW(hwnd, self._buf, 512) if hwnd else 0
        title = self._buf.value if n else ""
        if title != self._title:
            self._title = title
            self._class = self._cat.classify(self._proc_name, title)
            changed = True
        category, excluded = self._class
        if not hwnd or not self._proc_name:
            excluded = True           # no foreground window / our own dialogs / unreadable process

        now = time.perf_counter()
        if force_probe or changed or now - self._last_probe >= self._interval:
            self._password = None if excluded else self._probe()
            self._last_probe = time.perf_counter()
            self.last_probe_ms = (self._last_probe - now) * 1000

        lang = (_user32.GetKeyboardLayout(self._tid) or 0) & 0x3FF
        layout = "bn-system" if lang == LANG_BENGALI else "en" if lang in (LANG_ENGLISH, 0) else "other"
        return Context(category, layout, self._password, excluded)

    def ime_hint(self) -> Optional[str]:
        """Which Bangla input tool is running (cached 30 s). Process names only."""
        now = time.perf_counter()
        if now - self._ime_checked > 30:
            self._ime_checked = now
            self._ime = None
            for p in psutil.process_iter(["name"]):
                name = (p.info.get("name") or "").lower()
                if "avro" in name:
                    self._ime = "avro"
                    break
                if "bijoy" in name:
                    self._ime = "bijoy"
        return self._ime
