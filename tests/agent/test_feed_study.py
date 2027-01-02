import json
import os
import socket
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest

from keysdetc.agent.store import Store
from keysdetc.agent.ui.consent import CONSENT_VERSION


@pytest.mark.skipif(sys.platform != "win32", reason="Windows embedded EXE")
def test_feed_end_to_end_local_study(tmp_path):
    root = Path(__file__).resolve().parents[2]
    exe = root / "dist" / "KeySDetc" / "keysdetc-keys.exe"
    if not exe.exists():
        pytest.skip("dist KeySDetc build missing")
    subprocess.run([str(exe), "--stop"], capture_output=True)
    db = tmp_path / "study.db"
    data_dir = Path.home() / "AppData" / "Local" / "KeySDetc"
    spool = data_dir / "study-spool"
    backup = tmp_path / "spool-backup"
    backup.mkdir()
    existing = []
    if spool.exists():
        for block in spool.glob("*.json"):
            target = backup / block.name
            block.rename(target)
            existing.append(target)
    store = Store(data_dir)
    store.set_meta("identity", {
        "employee_id": "test", "consent_version": CONSENT_VERSION, "consent_at": 0})
    store.close()
    env = {"PYTHONPATH": str(root / "src")}
    invite = subprocess.run(
        [sys.executable, "-m", "keysdetc.study", "--db", str(db), "invite", "P001", "train"],
        cwd=root, env={**__import__("os").environ, **env},
        check=True, capture_output=True, text=True,
    )
    token = invite.stdout.strip().split("#", 1)[1]
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    service = subprocess.Popen(
        [sys.executable, "-m", "keysdetc.study", "--db", str(db), "serve",
         "--host", "127.0.0.1", "--port", str(port)],
        cwd=root, env={**__import__("os").environ, **env},
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    config = root / "dist" / "KeySDetc" / "agent.yaml"
    try:
        for _ in range(50):
            if service.poll() is not None:
                pytest.fail("local study service exited")
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=.2):
                    break
            except OSError:
                time.sleep(.1)
        else:
            pytest.fail("local study service did not start")
        token_file = tmp_path / "token.txt"
        token_file.write_text(token, encoding="utf-8")
        config.write_text(
            "study_url: http://127.0.0.1:" + str(port) + "\n"
            "study_token_file: " + str(token_file).replace("\\", "/") + "\n"
            "data_dir: " + str(Path.home() / "AppData" / "Local" / "KeySDetc").replace("\\", "/") + "\n",
            encoding="utf-8",
        )
        feed = tmp_path / "feed.txt"
        targets = [0x50, 0x4C, 0x41, 0x59, 0x20, 0x4D, 0x55, 0x53, 0x49, 0x43]
        ticks = 0
        lines = []
        for _ in range(5):
            for vk in targets:
                ticks += 100000
                lines.append("down %d %d" % (vk, ticks))
                ticks += 50000
                lines.append("up %d %d" % (vk, ticks))
        feed.write_text("\n".join(lines), encoding="ascii")
        result = subprocess.run([str(exe), "--feed", str(feed)], capture_output=True, text=True)
        assert result.returncode == 0
        blocks = list(spool.glob("study-block-*.json"))
        if blocks:
            block = max(blocks, key=lambda p: p.stat().st_mtime)
            block_data = json.loads(block.read_text(encoding="utf-8"))
            submit = subprocess.run(
                [sys.executable, "-m", "keysdetc.agent", "study-submit",
                 "--block", str(block), "--url", "http://127.0.0.1:" + str(port),
                 "--token", token, "--idempotency-key", block_data["idempotency_key"]],
                cwd=root, env={**__import__("os").environ, **env},
                capture_output=True, text=True,
            )
            if submit.returncode != 0:
                print("submit stdout:", submit.stdout)
                print("submit stderr:", submit.stderr)
                print("block key:", block_data["idempotency_key"])
                print("config:", config.read_text(encoding="utf-8"))
            assert submit.returncode == 0, submit.stderr
        for _ in range(100):
            with sqlite3.connect(db) as conn:
                count = conn.execute("SELECT COUNT(*) FROM blocks").fetchone()[0]
            if count:
                break
            time.sleep(.1)
        assert count == 1
    finally:
        service.terminate()
        service.wait(timeout=5)
        config.unlink(missing_ok=True)
        if spool.exists():
            for block in spool.glob("*.json"):
                block.unlink(missing_ok=True)
        for block in existing:
            spool.mkdir(parents=True, exist_ok=True)
            block.rename(spool / block.name)
