"""End-to-end test of V1 and V2 on one machine, with synthetic typists only.

    .venv-win\\Scripts\\python scripts\\e2e_v1_v2.py [--people 6] [--days 5] [--keep DIR]

What runs, all of it the real project code:
  1. the server (FastAPI + Alembic migrations) on 127.0.0.1 with a throwaway SQLite file;
  2. one agent per simulated person: KeystrokeProcessor -> Privatizer (shuffled zone bag)
     -> encrypted Store (DPAPI on Windows) -> Uploader, registered with a one-time code;
  3. one impostor session (SIM2 types on SIM1's laptop), recorded with `keysdetc-analyze takeover`;
  4. `keysdetc-analyze summary`, `baseline` (V1) and `compare` (V1 vs V2);
  5. "Delete my data" for one person, checked on the server.

No keyboard is read and nothing leaves this machine. The numbers are a pipeline check on
synthetic typists, not research results: real people are far less separable.
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import random
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import requests  # noqa: E402
import uvicorn  # noqa: E402

from keysdetc.agent.config import AgentConfig  # noqa: E402
from keysdetc.agent.pipeline import KeystrokeProcessor  # noqa: E402
from keysdetc.agent.privacy import Privatizer  # noqa: E402
from keysdetc.agent.store import Store  # noqa: E402
from keysdetc.agent.uploader import Uploader  # noqa: E402
from keysdetc.server.app import create_app  # noqa: E402
from keysdetc.server.config import Settings  # noqa: E402
from keysdetc.server.db import make_engine, upgrade  # noqa: E402
from keysdetc.sim.typist import FakeProvider, feed, type_text  # noqa: E402

TZ = 6.0                                  # Asia/Dhaka, the project default
DAY_NS = 86_400 * 1_000_000_000
SENTENCES = [
    "Please check the balance of the account and send me the statement today.",
    "select id, name, amount from transactions where branch = 12 order by id;",
    "Can you explain how this function works and why the test is failing?",
    "ok i will call you after lunch, the meeting moved to 3",
    "The quarterly report is attached, kindly review the figures in section 4.",
    "We need the signed form from the customer before we can open the account.",
    "thanks, i got it. will update the sheet and share it with the team soon",
    "update loans set status = 'closed' where id = 4471 and branch = 7;",
    "Could you summarise the main risks in this proposal in three short points?",
    "The server was restarted at noon and the backlog cleared within the hour.",
]
CATEGORIES = ("office", "messaging", "browser_other")


def local_time(day0_ns: int, day: int, hour: float) -> int:
    return day0_ns + day * DAY_NS + int(hour * 3600e9)


def profile(rng: random.Random) -> dict:
    """A person's typing rhythm: mean and spread of hold time and key-to-key flight (ms)."""
    return {"dwell": (rng.uniform(70, 135), rng.uniform(12, 30)),
            "flight": (rng.uniform(95, 230), rng.uniform(30, 70))}


def type_session(proc, prov, rng, prof, start_ns, n_bursts, categories):
    """Feed n_bursts sentences through an agent's processor, one category per burst."""
    t = start_ns
    drift = rng.uniform(0.95, 1.05)             # day-to-day variation
    dwell = (prof["dwell"][0] * drift, prof["dwell"][1])
    flight = (prof["flight"][0] * drift, prof["flight"][1])
    for i in range(n_bursts):
        prov.set(category=categories[i % len(categories)])
        ev = type_text(rng.choice(SENTENCES), start_ns=t, rng=rng, dwell_ms=dwell, flight_ms=flight)
        feed(proc, ev)
        t = ev[-1].ts_ns + int(rng.uniform(3, 40) * 1e9)
    return t


def analyze(db_url: str, *args: str) -> str:
    env = dict(os.environ, KEYSDETC_DATABASE_URL=db_url, KEYSDETC_TZ_OFFSET_HOURS=str(TZ))
    r = subprocess.run([sys.executable, "-m", "keysdetc.analysis.cli", *args], env=env,
                       capture_output=True, text=True, cwd=ROOT)
    if r.returncode != 0:
        raise SystemExit(f"keysdetc-analyze {' '.join(args)} failed:\n{r.stdout}\n{r.stderr}")
    return r.stdout


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--people", type=int, default=6)
    ap.add_argument("--days", type=int, default=5)
    ap.add_argument("--bursts-per-day", type=int, default=45)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--keep", type=Path, help="keep the database and results in this folder")
    a = ap.parse_args()
    if a.people < 3 or a.days < 3:
        ap.error("use at least 3 people and 3 days (the evaluation splits people's days)")

    work = Path(tempfile.mkdtemp(prefix="keysdetc-e2e-"))
    db_path = work / "server.db"
    db_url = f"sqlite:///{db_path.as_posix()}"
    admin = {"X-API-Key": secrets.token_urlsafe(16)}
    settings = Settings(database_url=db_url, admin_key=admin["X-API-Key"], tz_offset_hours=TZ)
    upgrade(db_url)
    engine = make_engine(db_url)
    app = create_app(settings, engine=engine)

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.02)
    base = f"http://127.0.0.1:{port}"
    print(f"server on {base} (SQLite {db_path})")
    ok = True
    try:
        health = requests.get(base + "/v1/health", timeout=5).json()
        print("health:", health)
        rng = random.Random(a.seed)
        tz = dt.timezone(dt.timedelta(hours=TZ))
        day0 = dt.datetime(2026, 12, 1, tzinfo=tz)
        day0_ns = int(day0.timestamp() * 1e9)
        agents = {}
        for i in range(1, a.people + 1):
            emp = f"SIM{i}"
            code = requests.post(base + "/v1/enrollment-codes", headers=admin, timeout=5,
                                 json={"employee_id": emp}).json()["enrollment_code"]
            store = Store(work / "laptops" / emp)          # real key handling: DPAPI on Windows
            store.set_meta("identity", {"employee_id": emp})
            prov = FakeProvider()
            priv = Privatizer(store.add)
            proc = KeystrokeProcessor(prov, priv.add, epoch_offset_ns=day0_ns)
            up = Uploader(AgentConfig(server_url=base, enrollment_code=code), store, str(uuid.uuid4()))
            agents[emp] = dict(store=store, prov=prov, proc=proc, up=up, prof=profile(rng),
                               rng=random.Random(rng.random()))

        last = a.days - 1
        for day in range(a.days):
            for emp, ag in agents.items():
                type_session(ag["proc"], ag["prov"], ag["rng"], ag["prof"],
                             int(local_time(0, day, 9.5)), a.bursts_per_day, CATEGORIES)
                if day == last and emp == "SIM1":
                    # SIM2 sits at SIM1's laptop from 15:00 local; uploads arrive as SIM1.
                    type_session(ag["proc"], ag["prov"], ag["rng"], agents["SIM2"]["prof"],
                                 int(local_time(0, day, 15.0)), 30, ("ai_chat",))
                ag["up"].run_once()
        print(f"uploaded {a.people} people x {a.days} days; one impostor session on day {a.days}")

        users = requests.get(base + "/v1/users", headers=admin, timeout=10).json()
        print(f"\n{'person':<8}{'devices':>8}{'keys':>9}{'days':>6}")
        for u in users:
            print(f"{u['employee_id']:<8}{u['devices']:>8}{u['enrollment']['keys']:>9}{u['enrollment']['days']:>6}")

        when = (day0 + dt.timedelta(days=last)).strftime("%Y-%m-%d")
        print("\n$ keysdetc-analyze takeover --owner SIM1 --impostor SIM2 ...")
        print(analyze(db_url, "takeover", "--owner", "SIM1", "--impostor", "SIM2",
                      "--start", f"{when} 15:00", "--end", f"{when} 16:30", "--notes", "e2e harness"))
        print("$ keysdetc-analyze --window 100 summary")
        print(analyze(db_url, "--window", "100", "summary"))
        for n in ("50", "100", "200"):
            print(f"$ keysdetc-analyze --window {n} baseline      # V1: scaled Manhattan")
            print(analyze(db_url, "--window", n, "baseline"))
        out = (a.keep or work) / "comparisons"
        print("$ keysdetc-analyze compare                      # V1 vs V2 (log of each scaled distance)")
        print(analyze(db_url, "compare", "--out", str(out)))

        victim = agents[f"SIM{a.people}"]
        victim["up"].delete_server_data()
        after = requests.get(base + f"/v1/users/SIM{a.people}", headers=admin, timeout=5).json()
        gone = after["enrollment"]["keys"] == 0
        ok &= gone
        print(f"[{'PASS' if gone else 'FAIL'}] 'Delete my data' for SIM{a.people}: "
              f"{after['enrollment']['keys']} keys left on the server")
    finally:
        server.should_exit = True
        time.sleep(0.5)
        engine.dispose()
        for ag in locals().get("agents", {}).values():
            ag["store"].close()
        if a.keep:
            a.keep.mkdir(parents=True, exist_ok=True)
            shutil.copy2(db_path, a.keep / "server.db")
            print(f"kept {a.keep / 'server.db'}")
        shutil.rmtree(work, ignore_errors=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
