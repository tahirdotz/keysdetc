"""One-time enrollment codes: a code registers one laptop for one person."""
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from keysdetc.server.models import AuditLog, Device, User, utcnow

from .conftest import ADMIN, bag_chunk, enrollment_code, ingest, register


def try_register(client, code, employee_id):
    return client.post("/v1/devices/register",
                       json={"enrollment_code": code, "employee_id": employee_id}).status_code


def devices(db):
    db.expire_all()
    return db.scalar(select(func.count()).select_from(Device))


def test_a_code_works_only_for_the_person_it_was_issued_to(client, db):
    _, victim = register(client, "E1")
    ingest(client, victim, [bag_chunk()])
    mine = enrollment_code(client, "E2")
    assert try_register(client, mine, "E1") == 403          # cannot become E1 and delete E1's data
    assert try_register(client, mine, "NEW") == 403         # cannot create a person either
    assert devices(db) == 1 and set(db.scalars(select(User.employee_id))) == {"E1", "E2"}
    assert try_register(client, mine, "E2") == 200          # the refused attempts did not use it up


def test_a_code_works_once(client, db):
    code = enrollment_code(client, "E1")
    assert try_register(client, code, "E1") == 200
    assert try_register(client, code, "E1") == 403
    assert devices(db) == 1


def test_a_code_expires(client, db):
    code = enrollment_code(client, "E1")
    db.scalars(select(User)).one().enroll_code_expires_at = utcnow() - timedelta(seconds=1)
    db.commit()
    assert try_register(client, code, "E1") == 403


def test_a_new_code_replaces_the_old_one(client):
    old, new = enrollment_code(client, "E1"), enrollment_code(client, "E1")
    assert try_register(client, old, "E1") == 403
    assert try_register(client, new, "E1") == 200


def test_a_code_can_be_typed_by_hand(client):
    code = enrollment_code(client, "E1")
    assert try_register(client, f" {code.lower().replace('-', ' ')} ", "E1") == 200


@pytest.mark.parametrize("code", ["", "-", "enroll-code-123"])
def test_no_code_is_accepted_for_someone_without_one(client, db, code):
    register(client, "E1")                                  # E1 exists and has no open code
    assert try_register(client, code, "E1") == 403
    assert devices(db) == 1


def test_a_purged_person_cannot_come_back_without_a_new_code(client, db):
    code = enrollment_code(client, "E1")
    assert client.delete("/v1/users/E1/data?purge=true", headers=ADMIN).status_code == 200
    assert try_register(client, code, "E1") == 403
    assert db.scalar(select(func.count()).select_from(User)) == 0


def test_a_second_laptop_needs_a_second_code_and_the_first_keeps_working(client):
    _, first = register(client, "E1", "pc-1")
    _, second = register(client, "E1", "pc-2")
    assert ingest(client, first, [bag_chunk()]).status_code == ingest(client, second, [bag_chunk()]).status_code == 200


def test_only_the_admin_can_issue_codes(client):
    _, auth = register(client, "E1")
    for headers in ({}, auth, {"X-API-Key": "wrong"}):
        assert client.post("/v1/enrollment-codes", headers=headers, json={"employee_id": "E1"}).status_code == 401
    client.patch("/v1/users/E1", headers=ADMIN, json={"active": False})
    assert client.post("/v1/enrollment-codes", headers=ADMIN, json={"employee_id": "E1"}).status_code == 409


def test_the_code_itself_is_never_stored(client, db):
    code = enrollment_code(client, "E1")
    user = db.scalars(select(User)).one()
    assert len(user.enroll_code_hash) == 64
    stored = f"{user.enroll_code_hash} {[(a.action, a.detail) for a in db.scalars(select(AuditLog))]}".upper()
    assert "ENROLLMENT_CODE_ISSUED" in stored
    assert code not in stored and code.replace("-", "") not in stored
