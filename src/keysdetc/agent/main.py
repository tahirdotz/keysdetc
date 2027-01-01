"""keysdetc-agent entry point.

  keysdetc-agent                 run the tray agent (Windows)
  keysdetc-agent diagnose        live check of hook / categories / password detection (Windows)
  keysdetc-agent status          counters per category
  keysdetc-agent dump [-n 3]     decrypt and print buffered chunks: see exactly what is stored
  keysdetc-agent delete-data     wipe local data (and server data if reachable)
  keysdetc-agent simulate        push synthetic typing through the real pipeline (any OS)
  keysdetc-agent zone-leak FILE  privacy analysis against a word list
"""
from __future__ import annotations

import argparse
import getpass
import json
import logging
import logging.handlers
import random
import sys
import threading
import time
import uuid
from pathlib import Path

from .categories import Categorizer
from .config import AgentConfig
from .core import AgentCore, format_status
from .store import Store
from .uploader import Uploader

log = logging.getLogger("keysdetc")
IS_WIN = sys.platform == "win32"


def _setup_logging(data_dir: Path, console: bool) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    handlers: list[logging.Handler] = [logging.handlers.RotatingFileHandler(
        data_dir / "agent.log", maxBytes=512_000, backupCount=2, encoding="utf-8")]
    if console:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, handlers=handlers,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def _delete_everything(core, store: Store, uploader: Uploader) -> str:
    if core is not None:
        core.set_paused(True)
        core.wipe()
    else:
        store.wipe_data()
    store.set_meta("paused", True)
    if not uploader.enabled or not store.get_meta("device"):
        return "Your data on this PC has been deleted. Nothing had been sent to a server."
    try:
        uploader.delete_server_data()
        return "Your data has been deleted from this PC and from the study server."
    except Exception as e:
        store.set_meta("pending_server_delete", True)
        log.warning("server delete failed: %r", e)
        return ("Your data on this PC has been deleted.\n\nThe study server could not be reached; "
                "the server copy will be deleted automatically as soon as it is reachable, "
                "before anything else is sent.")


def _categories_path(cfg: AgentConfig):
    """agent.yaml setting > categories.yaml next to the exe > the bundled default."""
    if cfg.categories_file:
        return Path(cfg.categories_file)
    beside = Path(sys.argv[0]).resolve().parent / "categories.yaml"
    return beside if beside.exists() else None


# ------------------------------------------------------------------ run
def cmd_run(cfg: AgentConfig, args) -> int:
    if not IS_WIN:
        print("The recording agent runs on Windows only. Try: simulate / status / dump.")
        return 2
    import ctypes
    from .ui import consent, tray
    from .win.context import WinContextProvider
    from .win.hook import KeyboardHook

    mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\KeySDetcAgent")
    if ctypes.windll.kernel32.GetLastError() == 183:      # ERROR_ALREADY_EXISTS
        return 0
    _setup_logging(cfg.data_path, console=False)
    store = Store(cfg.data_path, max_rows=cfg.max_buffered_chunks)

    ident = store.get_meta("identity")
    if not ident or ident.get("consent_version") != consent.CONSENT_VERSION:
        emp = consent.ask_consent((ident or {}).get("employee_id") or getpass.getuser())
        if not emp:
            return 0                                      # declined: nothing was recorded
        store.set_meta("identity", {"employee_id": emp, "consent_version": consent.CONSENT_VERSION,
                                    "consent_at": int(time.time())})

    cat_file = _categories_path(cfg)
    provider = WinContextProvider(Categorizer.load(cat_file), cfg.password_probe_interval_ms)
    core = AgentCore(cfg, store, provider)
    paused = bool(store.get_meta("paused", False))
    core.recording = not paused
    core.processor.paused = paused
    core.start()
    hook = KeyboardHook(core.push, lambda: core.recording, cfg.rehook_interval_s)
    hook.start()
    uploader = Uploader(cfg, store, session_id=str(uuid.uuid4()))
    stop = threading.Event()
    threading.Thread(target=uploader.loop, args=(stop,), name="keysdetc-upload", daemon=True).start()
    log.info("agent started (format=%s, upload=%s)", cfg.event_format, "on" if uploader.enabled else "off")

    def set_paused(p: bool) -> None:
        core.set_paused(p)
        store.set_meta("paused", p)

    def status() -> str:
        up = "local-only mode" if not uploader.enabled else (
            f"last upload error: {uploader.last_error}" if uploader.last_error else "server: ok")
        return format_status(store, core.privatizer.pending_keys()) + "\n" + up

    def pause_event_loop() -> None:
        import ctypes
        k = ctypes.windll.kernel32
        k.CreateEventW.restype = ctypes.c_void_p
        k.OpenEventW.restype = ctypes.c_void_p
        k.WaitForSingleObject.restype = ctypes.c_uint
        k.CloseHandle.restype = ctypes.c_int
        name = "Local\\KeySDetcAgentPause"
        handle = k.CreateEventW(None, False, False, name)
        if not handle:
            handle = k.OpenEventW(0x00100000 | 0x001, False, name)
        if handle:
            while k.WaitForSingleObject(handle, 0xFFFFFFFF) == 0:
                set_paused(not core.recording)
            k.CloseHandle(handle)

    threading.Thread(target=pause_event_loop, name="keysdetc-pause-event", daemon=True).start()

    if args.supervisor_child:
        while not stop.wait(1):
            pass
    else:
        tray.Tray(
            is_paused=lambda: not core.recording, set_paused=set_paused, status_text=status,
            delete_data=lambda: _delete_everything(core, store, uploader),
            about_text=consent.TEXT.read_text(encoding="utf-8"),
        ).run()                                           # blocks until Exit

    stop.set()
    hook.stop()
    core.stop()
    store.close()
    del mutex
    return 0


# ------------------------------------------------------------- diagnose
def cmd_diagnose(cfg: AgentConfig, args) -> int:
    if not IS_WIN:
        print("diagnose runs on Windows only.")
        return 2
    from .core import LLKHF_INJECTED
    from .pipeline import BENGALI_BLOCK
    from .win.context import WinContextProvider
    from .win.hook import KeyboardHook
    from ..common.zones import VK_PACKET

    counts = {"physical": 0, "injected": 0, "bangla_injected": 0}

    def push(ts, vk, scan, flags, wparam):                # counts only; nothing is kept
        if wparam in (0x100, 0x104):
            if flags & LLKHF_INJECTED:
                counts["injected"] += 1
                counts["bangla_injected"] += vk == VK_PACKET and scan in BENGALI_BLOCK
            else:
                counts["physical"] += 1

    cat_file = _categories_path(cfg)
    provider = WinContextProvider(Categorizer.load(cat_file), cfg.password_probe_interval_ms)
    hook = KeyboardHook(push, lambda: True, cfg.rehook_interval_s, measure=True)
    hook.start()
    print("Diagnose mode: NOTHING is stored. Switch between apps, click into a password box,\n"
          "type in Bangla (Avro/Bijoy) and watch the columns. Ctrl+C here to stop.\n")
    print(f"{'process':<22}{'category':<15}{'excl':<6}{'layout':<11}{'password':<10}{'probe ms':>9}"
          f"{'phys':>7}{'inj':>6}{'bn':>5}{'cb avg us':>11}{'cb max us':>11}")
    try:
        while True:
            time.sleep(1)
            c = provider.get(True)
            avg = hook.cb_total_ns / hook.cb_count / 1000 if hook.cb_count else 0
            pw = {True: "YES", False: "no", None: "unknown"}[c.password]
            print(f"{provider.last_process[:21]:<22}{c.category:<15}{str(c.excluded):<6}{c.layout:<11}"
                  f"{pw:<10}{provider.last_probe_ms:>9.1f}{counts['physical']:>7}{counts['injected']:>6}"
                  f"{counts['bangla_injected']:>5}{avg:>11.1f}{hook.cb_max_ns / 1000:>11.1f}")
    except KeyboardInterrupt:
        hook.stop()
    return 0


# ------------------------------------------------------- offline commands
def cmd_status(cfg: AgentConfig, args) -> int:
    print(format_status(Store(cfg.data_path)))
    return 0


def cmd_dump(cfg: AgentConfig, args) -> int:
    chunks = Store(cfg.data_path).peek(args.n)
    if not chunks:
        print("buffer is empty (everything uploaded, or nothing recorded yet)")
    for c in chunks:
        ev = c.pop("events")
        print(json.dumps(c))
        cols = "zone_a, zone_b, dwell_a_ns, down_down_ns" if c["format"] == "bag" else "t_down_ns, t_up_ns, zone"
        print(f"  {len(ev)} records [{cols}], first 5: {ev[:5]}")
    return 0


def cmd_delete(cfg: AgentConfig, args) -> int:
    store = Store(cfg.data_path)
    print(_delete_everything(None, store, Uploader(cfg, store, "cli")))
    return 0


def cmd_simulate(cfg: AgentConfig, args) -> int:
    from ..common.zones import CATEGORIES
    from ..sim.typist import FakeProvider, feed, type_text
    from .pipeline import KeystrokeProcessor
    from .privacy import Privatizer

    store = Store(cfg.data_path)
    provider = FakeProvider()
    priv = Privatizer(store.add, fmt=cfg.event_format, chunk_min=cfg.chunk_min_records)
    proc = KeystrokeProcessor(provider, priv.add, gap_ms=cfg.burst_gap_ms, min_keys=cfg.min_burst_keys,
                              epoch_offset_ns=time.time_ns())
    rng = random.Random(args.seed)
    sentences = [
        "Please check the balance of the account and send me the statement today.",
        "select id, name, amount from transactions where branch = 12 order by id;",
        "Can you explain how this function works and why the test is failing?",
        "ok i will call you after lunch, the meeting moved to 3",
        "The quarterly report is attached, kindly review the figures in section 4.",
    ]
    t = 0
    for i in range(args.bursts):
        provider.set(category=CATEGORIES[i % len(CATEGORIES)])
        ev = type_text(rng.choice(sentences), start_ns=t, rng=rng)
        feed(proc, ev)
        t = ev[-1].ts_ns + 3_000_000_000
    store.add_stats(dict(proc.counters))
    print(format_status(store, priv.pending_keys()))
    print(f"\ndata dir: {cfg.data_path}   (try: dump)")
    return 0


def cmd_zone_leak(cfg: AgentConfig, args) -> int:
    from ..sim.zone_leak import report
    print(report(Path(args.wordlist)))
    return 0


def cmd_study_submit(cfg: AgentConfig, args) -> int:
    from .study import read_block, submit

    token = args.token
    if args.token_file:
        token = args.token_file.read_text(encoding="utf-8").strip()
    if not token:
        print("A study token is required.")
        return 2
    try:
        payload = read_block(args.block)
        state = submit(args.url, token, payload, args.ca_bundle)
        print("Submitted block %d / %d (%s)." % (
            state["completed"], state["limit"], state["phase"]))
        return 0
    except Exception as e:
        print("study-submit failed: %s" % e)
        return 2


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="keysdetc-agent", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--config", type=Path, help="path to agent.yaml")
    p.add_argument("--data-dir", help="override data directory")
    p.add_argument("--supervisor-child", action="store_true", help=argparse.SUPPRESS)
    sub = p.add_subparsers(dest="cmd")
    sub.add_parser("run")
    sub.add_parser("diagnose")
    sub.add_parser("status")
    d = sub.add_parser("dump")
    d.add_argument("-n", type=int, default=3)
    sub.add_parser("delete-data")
    s = sub.add_parser("simulate")
    s.add_argument("--bursts", type=int, default=70)
    s.add_argument("--seed", type=int, default=1)
    z = sub.add_parser("zone-leak")
    z.add_argument("wordlist")
    ss = sub.add_parser("study-submit")
    ss.add_argument("--block", type=Path, required=True)
    ss.add_argument("--url", required=True)
    token = ss.add_mutually_exclusive_group(required=True)
    token.add_argument("--token")
    token.add_argument("--token-file", type=Path)
    ss.add_argument("--ca-bundle", default=True)
    args = p.parse_args(argv)

    cfg = AgentConfig.load(args.config)
    if args.data_dir:
        cfg.data_dir = args.data_dir
    return {
        None: cmd_run, "run": cmd_run, "diagnose": cmd_diagnose, "status": cmd_status, "dump": cmd_dump,
        "delete-data": cmd_delete, "simulate": cmd_simulate, "zone-leak": cmd_zone_leak,
        "study-submit": cmd_study_submit,
    }[args.cmd](cfg, args)


if __name__ == "__main__":
    sys.exit(main())
