import csv
import io
import json

import pytest
from fastapi.testclient import TestClient

from keysdetc.study.service import create_app, issue, report, submit, transaction
from keysdetc.study.results import summary


def sample(i):
    return {"zones": [i / 9] * 125, "positions": [i / 45] * 39}


def test_phase_pairing_and_reference_isolation(tmp_path):
    db = tmp_path / "trial.db"
    with pytest.raises(ValueError):
        issue(db, "P001", "impostor")
    for phase in ("train", "calibrate"):
        key = issue(db, "P001", phase)
        for i in range(1, 11):
            submit(db, key, i, sample(i))
    with pytest.raises(ValueError):
        issue(db, "P001", "train")
    for phase in ("genuine", "impostor"):
        key = issue(db, "P001", phase)
        for i in range(1, 5):
            submit(db, key, i, sample(3 if phase == "genuine" else 40))
    out = io.StringIO()
    report(db, out)
    rows = list(csv.DictReader(io.StringIO(out.getvalue())))
    assert len(rows) == 11 * 8
    assert {r["outcome"] for r in rows if r["phase"] == "impostor"} == {"detected"}
    assert {r["outcome"] for r in rows if r["phase"] == "genuine"} == {"accepted"}
    for name in {r["model"] for r in rows}:
        assert len({r["threshold"] for r in rows if r["model"] == name}) == 1
    aggregate = io.StringIO()
    summary(db, aggregate)
    totals = list(csv.DictReader(io.StringIO(aggregate.getvalue())))
    assert len(totals) == 11
    assert all(r["HTER"] == "0.0" and r["median_first_block_if_flagged"] == "1"
               and r["sessions_flagged"] == "1" for r in totals)
    with transaction(db) as conn:
        assert conn.execute("SELECT count(*) FROM blocks WHERE features IS NOT NULL").fetchone() == (20,)
        assert conn.execute("SELECT count(*) FROM blocks WHERE results IS NOT NULL AND features IS NOT NULL").fetchone() == (0,)


def test_ticket_limits_and_retries(tmp_path):
    db = tmp_path / "study.db"
    api = TestClient(create_app(db))
    assert api.get("/").status_code == 200
    assert api.get("/exercise.js").status_code == 200
    assert api.post("/block/1", json=sample(1)).status_code == 403
    token = issue(db, "P002", "train")
    api.headers["Authorization"] = "Bearer " + token
    assert api.post("/block/2", json=sample(1)).status_code == 409
    assert api.post("/block/1", json=dict(sample(1), text="invalid")).status_code == 422
    assert api.post("/block/1", content=json.dumps(sample(float("nan")))).status_code == 422
    assert api.post("/block/1", json=sample(1)).status_code == 200
    assert api.post("/block/1", json=sample(1)).status_code == 409
    assert api.post("/block/0").json()["completed"] == 1
    with transaction(db) as conn:
        conn.execute("UPDATE tickets SET expires=0")
    assert api.post("/block/0").status_code == 403
    renewal = issue(db, "P002", "train")
    assert submit(db, renewal)["limit"] == 9


def test_idempotency_key_replays_response(tmp_path):
    db = tmp_path / "study.db"
    api = TestClient(create_app(db))
    token = issue(db, "P004", "train")
    api.headers["Authorization"] = "Bearer " + token
    key = "block-key-1"
    first = api.post("/block/1", json=sample(1), headers={"Idempotency-Key": key})
    second = api.post("/block/1", json=sample(2), headers={"Idempotency-Key": key})
    different = api.post("/block/1", json=sample(3),
                          headers={"Idempotency-Key": "block-key-2"})
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    assert different.status_code == 409
    with transaction(db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM blocks").fetchone()[0] == 1


def test_next_phase_can_be_issued_once_a_renewed_link_finishes_the_phase(tmp_path):
    db = tmp_path / "study.db"
    first = issue(db, "P003", "train")
    for i in range(1, 7):
        submit(db, first, i, sample(i))
    with transaction(db) as conn:
        conn.execute("UPDATE tickets SET expires=0")
    renewal = issue(db, "P003", "train")
    for i in range(1, 5):
        submit(db, renewal, i, sample(i))
    with pytest.raises(ValueError, match="already complete"):
        issue(db, "P003", "train")
    issue(db, "P003", "calibrate")        # used to wait up to 24 h for the renewal to expire
    with pytest.raises(ValueError, match="Finish the current session"):
        issue(db, "P003", "genuine")      # the calibrate link is open and unfinished
