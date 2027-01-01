"""Local integration check with Chrome, a disposable DB and synthetic trials."""
import json
import math
import random
import socket
import tempfile
import threading
import time
from pathlib import Path

import uvicorn
from playwright.sync_api import sync_playwright

from keysdetc.agent.study import summarize
from keysdetc.study.service import create_app, issue, submit, transaction


def check(path, url):
    rng = random.Random(42)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page()
        page.set_default_timeout(5000)
        page.goto(url)
        page.wait_for_selector("#pad")
        for phase in ("train", "calibrate", "genuine"):
            token = issue(path, "P001", phase)
            for step in range(1, 5 if phase == "genuine" else 11):
                rows = [[rng.randint(40, 600)/1000 for _ in range(19)] for _ in range(5)]
                expected = summarize(rows)
                payload = page.evaluate("rows => summarize(rows)", rows)
                for x, y in zip(payload["zones"], expected["zones"], strict=True):
                    if x is None:
                        assert y is None
                    else:
                        assert math.isclose(x, y, abs_tol=1e-9)
                for x, y in zip(payload["positions"], expected["positions"], strict=True):
                    assert math.isclose(x, y, abs_tol=1e-9)
                submit(path, token, step, payload)
        token = issue(path, "P001", "impostor")
        page.goto("about:blank")
        page.goto(url+"#"+token)
        page.click("#start")
        page.keyboard.type("play ")
        page.evaluate("document.getElementById('pad').blur()")
        page.wait_for_selector("#start:enabled")
        assert submit(path, token)["completed"] == 0
        page.click("#start")
        page.keyboard.type("play music"*5)
        page.wait_for_selector('#progress[value="1"]')
        assert submit(path, token)["completed"] == 1
        with transaction(path) as db:
            features, results = db.execute("SELECT features,results FROM blocks ORDER BY rowid DESC").fetchone()
            assert features is None
            scores = json.loads(results)
            assert len(scores) == 11 and all(r["flag"] is not None for r in scores.values())
        browser.close()
        print("Feature parity, discard on blur, trial submission and 11 paired outcomes passed.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder, socket.socket() as sock:
        path = Path(folder)/"study.db"
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(create_app(path), log_level="warning"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(.05)
            check(path, f"http://127.0.0.1:{sock.getsockname()[1]}/")
        finally:
            server.should_exit = True
            thread.join(5)
