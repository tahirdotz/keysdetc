"""End-to-end check of the running server using the real agent code, then cleans up after itself.

    ~/keysdetc/venv/bin/python ~/keysdetc/smoke_test.py [https://127.0.0.1:8450]

Simulates a typist "SMOKE-TEST", uploads through the real Uploader (HTTPS, cert check on),
confirms the server stored it, then deletes and purges that user so no test data is left behind.
"""
import os
import random
import sys
import tempfile
import time
import uuid
from pathlib import Path

import requests

from keysdetc.agent.config import AgentConfig
from keysdetc.agent.pipeline import KeystrokeProcessor
from keysdetc.agent.privacy import Privatizer
from keysdetc.agent.store import Store
from keysdetc.agent.uploader import Uploader
from keysdetc.sim.typist import FakeProvider, feed, type_text

HERE = Path(__file__).resolve().parent
URL = sys.argv[1] if len(sys.argv) > 1 else "https://127.0.0.1:8450"
CERT = str(HERE / "certs" / "cert.pem")
EMP = "SMOKE-TEST"
ADMIN = {"X-API-Key": os.environ["KEYSDETC_ADMIN_KEY"]}


def main() -> int:
    print("health:", requests.get(f"{URL}/v1/health", verify=CERT, timeout=10).json())
    with tempfile.TemporaryDirectory(dir=HERE / "tmp") as d:
        store = Store(Path(d), key=os.urandom(32))
        store.set_meta("identity", {"employee_id": EMP})
        priv = Privatizer(store.add)
        prov = FakeProvider("messaging")
        proc = KeystrokeProcessor(prov, priv.add, epoch_offset_ns=time.time_ns())
        text = "this is a normal chat message typed by an intern during the working day ok"
        t = 0
        for i in range(6):
            prov.set(category=["messaging", "code_db", "office"][i % 3])
            ev = type_text(text * 2, start_ns=t, rng=random.Random(i))
            feed(proc, ev)
            t = ev[-1].ts_ns + 5_000_000_000
        r = requests.post(f"{URL}/v1/enrollment-codes", json={"employee_id": EMP}, headers=ADMIN, verify=CERT, timeout=10)
        r.raise_for_status()
        cfg = AgentConfig(server_url=URL, enrollment_code=r.json()["enrollment_code"], tls_verify=CERT)
        up = Uploader(cfg, store, str(uuid.uuid4()))
        sent = up.run_once()
        print(f"uploaded {sent} chunks, {store.count()} left on the 'laptop'")
        users = requests.get(f"{URL}/v1/users", headers=ADMIN, verify=CERT, timeout=10).json()
        me = [u for u in users if u.get("employee_id") == EMP]
        print("server sees:", me)
        ok = sent == 6 and store.count() == 0 and me
    r = requests.delete(f"{URL}/v1/users/{EMP}/data", params={"purge": "true"}, headers=ADMIN, verify=CERT, timeout=10)
    print("cleanup:", r.status_code, r.text[:200])
    left = [u for u in requests.get(f"{URL}/v1/users", headers=ADMIN, verify=CERT, timeout=10).json()
            if u.get("employee_id") == EMP]
    print("RESULT:", "PASS" if ok and not left else "FAIL")
    return 0 if ok and not left else 1


if __name__ == "__main__":
    sys.exit(main())
