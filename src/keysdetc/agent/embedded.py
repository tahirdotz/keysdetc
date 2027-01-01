"""In-process Python runtime used by the C# supervisor."""
from __future__ import annotations

import getpass
import os
import threading
import time
import uuid
from pathlib import Path

from .categories import Categorizer
from .config import AgentConfig
from .core import AgentCore
from .store import Store
from .uploader import Uploader
from .main import _categories_path, _setup_logging

_runtime = None
_cfg = None


def start(config_path=None) -> int:
    """Start V1 storage/upload, V2 background compare, and V3 submit support."""
    global _runtime, _cfg
    if _runtime is not None:
        return 1
    from .ui import consent
    from .win.context import WinContextProvider

    _cfg = AgentConfig.load(Path(config_path) if config_path else None)
    _setup_logging(_cfg.data_path, console=False)
    store = Store(_cfg.data_path, max_rows=_cfg.max_buffered_chunks)
    ident = store.get_meta("identity")
    if not ident or ident.get("consent_version") != consent.CONSENT_VERSION:
        emp = consent.ask_consent((ident or {}).get("employee_id") or getpass.getuser())
        if not emp:
            store.close()
            return 0
        store.set_meta("identity", {"employee_id": emp,
                                    "consent_version": consent.CONSENT_VERSION,
                                    "consent_at": int(time.time())})
    provider = WinContextProvider(Categorizer.load(_categories_path(_cfg)),
                                  _cfg.password_probe_interval_ms)
    core = AgentCore(_cfg, store, provider)
    paused = bool(store.get_meta("paused", False))
    core.recording = not paused
    core.processor.paused = paused
    core.start()
    uploader = Uploader(_cfg, store, session_id=str(uuid.uuid4()))
    stop = threading.Event()
    threading.Thread(target=uploader.loop, args=(stop,), name="keysdetc-upload",
                     daemon=True).start()

    def pause_event_loop() -> None:
        import ctypes
        k = ctypes.windll.kernel32
        k.CreateEventW.restype = ctypes.c_void_p
        k.OpenEventW.restype = ctypes.c_void_p
        k.WaitForSingleObject.restype = ctypes.c_uint
        k.CloseHandle.restype = ctypes.c_int
        handle = k.CreateEventW(None, False, False, "Local\\KeySDetcAgentPause")
        if not handle:
            handle = k.OpenEventW(0x00100000 | 0x001, False,
                                  "Local\\KeySDetcAgentPause")
        if handle:
            while k.WaitForSingleObject(handle, 0xFFFFFFFF) == 0:
                core.set_paused(not core.recording)
                store.set_meta("paused", not core.recording)
            k.CloseHandle(handle)

    threading.Thread(target=pause_event_loop, name="keysdetc-pause-event",
                     daemon=True).start()
    _runtime = core

    from ..analysis import service
    service.start(_cfg.data_path)
    return 1


def push(ts_ns: int, vk: int, scan: int, flags: int, wparam: int) -> None:
    """Called by C# for every raw down/up event."""
    if _runtime is not None:
        _runtime.push(ts_ns, vk, scan, flags, wparam)


def submit_block(path: str) -> bool:
    """Submit a C#-written V3 block using existing Python study-submit."""
    if _cfg is None or not _cfg.study_url or not _cfg.study_token_file:
        return False
    from .study import read_block, submit
    token = Path(_cfg.study_token_file).read_text(encoding="utf-8").strip()
    if not token:
        return False
    submit(_cfg.study_url, token, read_block(Path(path)), _cfg.study_ca_bundle)
    return True
