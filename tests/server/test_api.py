import gzip
import json
import threading
import time
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import func, inspect, select

from keysdetc.server.models import (
    Alert, AuditLog, Base, Burst, DigraphEvent, KeystrokeEvent, RiskState, User, aware, utcnow,
)

from .conftest import ADMIN, bag_chunk, enrollment_code, ingest, register

ROOT = Path(__file__).resolve().parents[2]


# ----------------------------------------------------------- schema / spec
def test_migration_creates_exactly_the_model_tables(app):
    tables = set(inspect(app.state.engine).get_table_names()) - {"alembic_version"}
    assert tables == set(Base.metadata.tables)
    assert {"users", "devices", "keystroke_events", "features", "models", "scores", "alerts", "audit_log"} <= tables


def test_no_table_has_a_column_that_could_hold_a_key_or_text(app):
    insp = inspect(app.state.engine)
    for t in ("digraph_events", "keystroke_events", "bursts"):
        cols = {c["name"] for c in insp.get_columns(t)}
        assert not cols & {"key", "vk", "scan", "char", "text", "title", "process", "window_title"}


def test_committed_openapi_yaml_is_current():
    from keysdetc.server.cli import openapi_yaml
    committed = (ROOT / "openapi.yaml").read_text(encoding="utf-8")
    assert committed == openapi_yaml(), "run: keysdetc-server export-openapi openapi.yaml"
    assert "/v1/risk/{user_id}" in committed


def test_health(client):
    assert client.get("/v1/health").json()["database"] == "ok"


# ------------------------------------------------------------------- auth
def test_register_requires_enrollment_code(client):
    r = client.post("/v1/devices/register", json={"enrollment_code": "nope", "employee_id": "E1"})
    assert r.status_code == 403


def test_device_and_admin_auth_enforced(client):
    assert ingest(client, {}, [bag_chunk()]).status_code == 401
    assert ingest(client, {"Authorization": "Bearer wrong"}, [bag_chunk()]).status_code == 401
    for path in ("/v1/users", "/v1/alerts", "/v1/risk/E1", "/v1/audit"):
        assert client.get(path).status_code == 401
        assert client.get(path, headers={"X-API-Key": "wrong"}).status_code == 401
    _, auth = register(client)
    assert client.get("/v1/users", headers=auth).status_code == 401        # device token is not an admin key


def test_token_is_stored_only_as_hash(client, db):
    body, _ = register(client)
    from keysdetc.server.models import Device
    dev = db.get(Device, body["device_id"])
    assert body["device_token"] not in dev.token_hash and len(dev.token_hash) == 64


# ----------------------------------------------------------------- ingest
def test_ingest_bag_is_stored_and_idempotent(client, db):
    body, auth = register(client)
    chunks = [bag_chunk(70, "office"), bag_chunk(80, "cbs")]
    assert ingest(client, auth, chunks).json() == {"accepted": 2, "duplicates": 0}
    assert ingest(client, auth, chunks).json() == {"accepted": 0, "duplicates": 2}     # agent retry is harmless
    assert db.scalar(select(func.count()).select_from(DigraphEvent)) == 150
    assert db.scalar(select(func.count()).select_from(KeystrokeEvent)) == 0
    row = db.scalars(select(DigraphEvent).where(DigraphEvent.burst_id == chunks[1]["burst_id"])).first()
    assert (row.user_id, row.device_id, row.category, row.layout) == (body["user_id"], body["device_id"], "cbs", "en")
    assert sorted(r for r in db.execute(select(DigraphEvent.zone_a, DigraphEvent.zone_b, DigraphEvent.dwell_a_ns,
                  DigraphEvent.dd_ns).where(DigraphEvent.burst_id == chunks[0]["burst_id"])).all()) \
        == sorted(tuple(e) for e in chunks[0]["events"])


def test_ingest_accepts_gzip_body(client, db):
    _, auth = register(client)
    payload = {"session_id": str(uuid.uuid4()), "agent_version": "0.1.0", "chunks": [bag_chunk()]}
    r = client.post("/v1/ingest", content=gzip.compress(json.dumps(payload).encode()),
                    headers={**auth, "Content-Type": "application/json", "Content-Encoding": "gzip"})
    assert r.status_code == 200 and r.json()["accepted"] == 1
    bad = client.post("/v1/ingest", content=b"not gzip", headers={**auth, "Content-Encoding": "gzip"})
    assert bad.status_code == 400


def test_ingest_ordered_keeps_raw_rows_and_derives_digraphs(client, db):
    _, auth = register(client)
    t0 = 1_794_400_000_000_000_000
    ev = [[t0 + i * 150_000_000, t0 + i * 150_000_000 + 90_000_000, i % 15] for i in range(20)]
    chunk = {"format": "ordered", "burst_id": str(uuid.uuid4()), "category": "code_db", "layout": "en",
             "started_at_ns": t0, "n_keys": 20, "events": ev}
    assert ingest(client, auth, [chunk]).json()["accepted"] == 1
    assert db.scalar(select(func.count()).select_from(KeystrokeEvent)) == 20
    rows = db.execute(select(DigraphEvent.zone_a, DigraphEvent.zone_b, DigraphEvent.dwell_a_ns, DigraphEvent.dd_ns)
                      .order_by(DigraphEvent.id)).all()
    assert len(rows) == 19 and rows[0] == (0, 1, 90_000_000, 150_000_000)


@pytest.mark.parametrize("mutate", [
    lambda c: c["events"].__setitem__(0, [15, 0, 1, 1]),            # zone out of range
    lambda c: c["events"].__setitem__(0, [0, 1, 2]),                # wrong arity
    lambda c: c["events"].__setitem__(0, ["a", "b", 1, 1]),         # characters are not accepted anywhere
    lambda c: c.__setitem__("category", "games"),
    lambda c: c.__setitem__("layout", "Bangla (Avro) - secret window title"),
    lambda c: c.__setitem__("burst_id", "not-a-uuid"),
    lambda c: c.__setitem__("window_title", "x") or c.__setitem__("events", []),
])
def test_invalid_chunks_are_rejected_with_422(client, db, mutate):
    _, auth = register(client)
    c = bag_chunk()
    mutate(c)
    assert ingest(client, auth, [c]).status_code == 422
    assert db.scalar(select(func.count()).select_from(Burst)) == 0


def test_deactivated_user_is_refused(client):
    _, auth = register(client)
    code = enrollment_code(client, "E1")
    assert client.patch("/v1/users/E1", headers=ADMIN, json={"active": False}).json()["active"] is False
    assert ingest(client, auth, [bag_chunk()]).status_code == 403
    assert client.post("/v1/devices/register", json={"enrollment_code": code, "employee_id": "E1"}).status_code == 403


# ------------------------------------------------------------------ users
def test_user_summary_shows_collection_enrollment_and_liveness(client):
    _, a1 = register(client, "E1")
    register(client, "E1", hostname="pc-2")                              # same person, second device
    register(client, "E2")
    now_ns = time.time_ns()
    ingest(client, a1, [bag_chunk(70, "office", now_ns), bag_chunk(80, "cbs", now_ns),
                        bag_chunk(64, "cbs", now_ns - 3 * 86_400_000_000_000)])
    users = {u["employee_id"]: u for u in client.get("/v1/users", headers=ADMIN).json()}
    e1 = users["E1"]
    assert e1["devices"] == 2 and e1["keys_by_category"] == {"office": 71, "cbs": 146}
    assert e1["keys_total"] == 217 and e1["keys_today"] == 152
    # enough keys, but only 2 different days: not ready yet
    assert e1["enrollment"] == {"keys": 217, "required": 100, "days": 2, "required_days": 3, "ready": False}
    assert e1["days_since_start"] == 4                                   # first data 3 days ago = pilot day 4
    assert e1["last_seen_at"] and e1["last_data_at"]
    assert users["E2"]["keys_total"] == 0 and users["E2"]["last_data_at"] is None
    assert users["E2"]["enrollment"]["ready"] is False
    assert users["E2"]["first_data_day"] is None and users["E2"]["days_since_start"] == 0

    days = client.get("/v1/users/E1/collection", headers=ADMIN).json()
    assert len({d["day"] for d in days}) == 2 and sum(d["keys"] for d in days) == 217
    assert e1["first_data_day"] == min(d["day"] for d in days)

    ingest(client, a1, [bag_chunk(64, "office", now_ns - 86_400_000_000_000)])   # a third day
    e1 = client.get("/v1/users/E1", headers=ADMIN).json()
    assert e1["enrollment"]["days"] == 3 and e1["enrollment"]["ready"] is True
    assert client.get("/v1/users/NOPE", headers=ADMIN).status_code == 404


def test_create_user_and_duplicate(client):
    r = client.post("/v1/users", headers=ADMIN, json={"employee_id": "E9", "display_name": "Nine"})
    assert r.status_code == 201 and r.json()["display_name"] == "Nine"
    assert client.post("/v1/users", headers=ADMIN, json={"employee_id": "E9"}).status_code == 409


# ------------------------------------------------------------ risk / alerts
def test_risk_is_unknown_before_any_model_and_score_says_so(client):
    register(client)
    r = client.get("/v1/risk/E1", headers=ADMIN).json()
    assert (r["tier"], r["enrolled"], r["score"], r["attributed_user"]) == ("unknown", False, None, None)
    assert client.post("/v1/score/E1", headers=ADMIN, json={"events": [[0, 1, 5, 9]]}).status_code == 409
    assert client.get("/v1/risk/NOPE", headers=ADMIN).status_code == 404


def test_risk_returns_score_tier_and_attributed_user(client, db):
    a, _ = register(client, "E1")
    b, _ = register(client, "E2")
    db.add(RiskState(user_id=a["user_id"], score=0.91, risk=0.84, tier="high",
                     attributed_user_id=b["user_id"], updated_at=utcnow()))
    db.commit()
    r = client.get("/v1/risk/E1", headers=ADMIN).json()
    assert (r["score"], r["risk"], r["tier"]) == (0.91, 0.84, "high")
    assert r["attributed_user"]["employee_id"] == "E2" and r["tolerance_active"] is False


def _alert(db, client, auth, uid, other):
    sess = str(uuid.uuid4())
    now_ns = time.time_ns()
    recent, old = bag_chunk(started_at_ns=now_ns), bag_chunk(started_at_ns=now_ns - 3_600_000_000_000)
    ingest(client, auth, [recent, old], session_id=sess)
    al = Alert(user_id=uid, session_id=sess, tier="medium", risk=0.7, attributed_user_id=other)
    db.add(al)
    db.commit()
    return al.id, recent["burst_id"], old["burst_id"]


def test_alert_yes_raises_tolerance_and_excludes_data_from_training(client, db):
    a, auth = register(client, "E1")
    b, _ = register(client, "E2")
    aid, recent, old = _alert(db, client, auth, a["user_id"], b["user_id"])
    listed = client.get("/v1/alerts?status=open", headers=ADMIN).json()
    assert [x["id"] for x in listed] == [aid] and listed[0]["attributed_user"]["employee_id"] == "E2"

    r = client.post(f"/v1/alerts/{aid}/respond", headers=ADMIN, json={"answer": "yes"})
    assert r.status_code == 200 and r.json()["status"] == "confirmed_self"
    assert client.get("/v1/risk/E1", headers=ADMIN).json()["tolerance_active"] is True
    db.expire_all()
    assert db.get(Burst, recent).exclude_from_training is True
    assert db.get(Burst, old).exclude_from_training is False               # an hour earlier: untouched
    assert aware(db.get(RiskState, a["user_id"]).tolerance_until) > utcnow() + timedelta(minutes=10)
    assert client.post(f"/v1/alerts/{aid}/respond", headers=ADMIN, json={"answer": "no"}).status_code == 409
    assert client.get("/v1/alerts?status=open", headers=ADMIN).json() == []


def test_alert_no_creates_incident_in_audit_log(client, db):
    a, auth = register(client, "E1")
    b, _ = register(client, "E2")
    aid, recent, _ = _alert(db, client, auth, a["user_id"], b["user_id"])
    r = client.post(f"/v1/alerts/{aid}/respond", headers=ADMIN, json={"answer": "no"})
    assert r.json()["status"] == "incident"
    inc = db.scalars(select(AuditLog).where(AuditLog.action == "incident_created")).one()
    assert inc.user_id == a["user_id"] and inc.detail["attributed_user_id"] == b["user_id"]
    assert db.get(Burst, recent).exclude_from_training is True             # never learn from it
    assert client.get("/v1/risk/E1", headers=ADMIN).json()["tolerance_active"] is False
    assert client.get("/v1/alerts?user_id=E2", headers=ADMIN).json() == []
    assert client.post("/v1/alerts/999/respond", headers=ADMIN, json={"answer": "no"}).status_code == 404


# ----------------------------------------------------------------- delete
def _counts(db, uid):
    return (db.scalar(select(func.count()).select_from(Burst).where(Burst.user_id == uid)),
            db.scalar(select(func.count()).select_from(DigraphEvent).where(DigraphEvent.user_id == uid)))


def test_delete_my_data_removes_only_that_users_data(client, db):
    a, auth_a = register(client, "E1")
    b, auth_b = register(client, "E2")
    ingest(client, auth_a, [bag_chunk(), bag_chunk()])
    ingest(client, auth_b, [bag_chunk()])
    db.add(Alert(user_id=a["user_id"], tier="high", risk=0.9))
    db.commit()
    r = client.delete("/v1/users/me/data", headers=auth_a)
    assert r.status_code == 200 and r.json()["deleted"]["bursts"] == 2 and r.json()["deleted"]["alerts"] == 1
    assert _counts(db, a["user_id"]) == (0, 0)
    assert _counts(db, b["user_id"]) == (1, 70)
    assert db.scalars(select(AuditLog).where(AuditLog.action == "user_data_deleted")).one().user_id == a["user_id"]
    assert ingest(client, auth_a, [bag_chunk()]).json()["accepted"] == 1    # can resume afterwards


def test_admin_purge_removes_user_and_revokes_devices(client, db):
    a, auth = register(client, "E1")
    ingest(client, auth, [bag_chunk()])
    r = client.delete("/v1/users/E1/data?purge=true", headers=ADMIN)
    assert r.json()["deleted"]["users"] == 1 and r.json()["deleted"]["devices"] == 1
    assert db.scalar(select(func.count()).select_from(User)) == 0
    assert ingest(client, auth, [bag_chunk()]).status_code == 401
    assert client.get("/v1/audit", headers=ADMIN).json()[0]["action"] == "user_data_deleted"


# ------------------------------------------------- real agent -> real server
def test_agent_pipeline_uploads_to_live_server_end_to_end(app, client, db, tmp_path):
    import random
    import socket

    import uvicorn

    from keysdetc.agent.config import AgentConfig
    from keysdetc.agent.pipeline import KeystrokeProcessor
    from keysdetc.agent.privacy import Privatizer
    from keysdetc.agent.store import Store
    from keysdetc.agent.uploader import Uploader
    from keysdetc.sim.typist import FakeProvider, feed, type_text

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.02)
    try:
        store = Store(tmp_path / "agent", key=b"\x05" * 32)
        store.set_meta("identity", {"employee_id": "INTERN-7"})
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
        n_chunks = store.count()
        assert n_chunks == 6
        code = enrollment_code(client, "INTERN-7")
        up = Uploader(AgentConfig(server_url=f"http://127.0.0.1:{port}", enrollment_code=code), store, str(uuid.uuid4()))
        assert up.run_once() == n_chunks and store.count() == 0

        u = db.scalars(select(User)).one()
        assert u.employee_id == "INTERN-7"
        assert set(db.scalars(select(Burst.category))) == {"messaging", "code_db", "office"}
        assert db.scalar(select(func.sum(Burst.n_keys))) == 6 * len(text) * 2

        store.add({**bag_chunk(), "format": "weird"})                      # poison chunk: dropped, not retried forever
        assert up.run_once() == 0 and store.count() == 0
        up.delete_server_data()
        assert db.scalar(select(func.count()).select_from(DigraphEvent)) == 0
    finally:
        server.should_exit = True
