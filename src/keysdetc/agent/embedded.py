"""In-process Python runtime used by the C# supervisor."""
from __future__ import annotations

import getpass
import json
import logging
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
_store = None
_uploader = None
_uploader_stop = None
_uploader_thread = None
_v2_control = None
log = logging.getLogger("keysdetc")


def start(config_path=None) -> int:
    """Start embedded V1/V2 work for the native V3 keylogger supervisor."""
    global _runtime, _cfg, _store, _uploader, _uploader_stop, _uploader_thread, _v2_control
    if _runtime is not None:
        return 1
    from .ui import consent
    from .win.context import WinContextProvider

    _cfg = AgentConfig.load(Path(config_path) if config_path else None)
    _setup_logging(_cfg.data_path, console=False)
    _store = Store(_cfg.data_path, max_rows=_cfg.max_buffered_chunks)
    store = _store
    ident = store.get_meta("identity")
    if not ident or ident.get("consent_version") != consent.CONSENT_VERSION:
        emp = consent.ask_consent((ident or {}).get("employee_id") or getpass.getuser())
        if not emp:
            store.close()
            _store = None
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
    _uploader = uploader
    _uploader_stop = threading.Event()
    _uploader_thread = threading.Thread(target=uploader.loop, args=(_uploader_stop,),
                                        name="keysdetc-upload", daemon=True)
    _uploader_thread.start()

    _runtime = core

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
                set_paused(not core.recording)
            k.CloseHandle(handle)

    threading.Thread(target=pause_event_loop, name="keysdetc-pause-event",
                     daemon=True).start()
    from ..analysis import service
    _v2_control = service.start(_cfg.data_path, _cfg.v2_database_url)
    retry_spool()
    return 1


def stop() -> None:
    """Stop embedded V1 work and close its store."""
    global _runtime, _store, _uploader, _uploader_stop, _uploader_thread, _v2_control
    if _runtime is None:
        return
    if _uploader_stop is not None:
        _uploader_stop.set()
    _runtime.stop()
    if _uploader_thread is not None:
        _uploader_thread.join(timeout=5)
    if _v2_control is not None:
        stop_event, thread = _v2_control
        stop_event.set()
        thread.join(timeout=5)
    if _store is not None:
        _store.close()
    _runtime = None
    _store = None
    _uploader = None
    _uploader_stop = None
    _uploader_thread = None
    _v2_control = None


def push(ts_ns: int, vk: int, scan: int, flags: int, wparam: int) -> None:
    """Called by C# for every raw down/up event."""
    if _runtime is not None:
        _runtime.push(ts_ns, vk, scan, flags, wparam)


def is_paused() -> bool:
    """Return the native supervisor's current all-collection pause state."""
    return _runtime is None or not _runtime.recording


def set_paused(paused: bool) -> bool:
    """Set and persist the pause state used by the embedded V1 processor."""
    if _runtime is None or _store is None:
        return False
    _runtime.set_paused(bool(paused))
    _store.set_meta("paused", bool(paused))
    return True


def delete_data() -> bool:
    """Delete V1/V2 data and the native V3 log through the shared delete path."""
    if _runtime is None or _store is None or _uploader is None:
        return False
    from .main import _delete_everything
    _delete_everything(_runtime, _store, _uploader)
    return True


def submit_block(path: str) -> bool:
    """Submit a legacy fixed-prompt block when compatibility study settings exist."""
    try:
        if _cfg is None or not _cfg.study_url or not _cfg.study_token_file:
            return False
        from .study import read_block, submit
        token = Path(_cfg.study_token_file).read_text(encoding="utf-8").strip()
        if not token:
            return False
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        key = data.get("idempotency_key")
        submit(_cfg.study_url, token, read_block(Path(path)), _cfg.study_ca_bundle, key)
        return True
    except Exception:
        log.exception("study submit failed")
        return False


def retry_spool() -> None:
    """Retry all completed V3 blocks left in the spool."""
    if _cfg is None:
        return
    spool = _cfg.data_path / "study-spool"
    if not spool.exists():
        return
    for block in spool.glob("*.json"):
        if submit_block(str(block)):
            try:
                block.unlink(missing_ok=True)
            except Exception:
                log.exception("study spool delete failed")
