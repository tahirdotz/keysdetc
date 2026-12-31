"""Deleting someone who took part in an impostor test.

The intruder's typing is stored under the owner's account, so "everything
collected about you" covers rows that carry another person's user id.
"""
import pytest
from sqlalchemy import func, select

from keysdetc.analysis.takeover import record
from keysdetc.server.models import Burst, DigraphEvent, Feature, Score, TakeoverSession, User

from .conftest import ADMIN, bag_chunk, ingest, register

OWN_TYPING = 1_794_400_000_000_000_000                      # before the session
TAKEOVER = OWN_TYPING + 3_600_000_000_000                   # one hour later


def count(db, model, *where):
    db.expire_all()
    return db.scalar(select(func.count()).select_from(model).where(*where))


@pytest.fixture
def people(client, db, settings):
    """P4 typed 80 records on P1's laptop. Both also have typing of their own."""
    owner, owner_auth = register(client, "P1")
    ingest(client, owner_auth, [bag_chunk(70, started_at_ns=OWN_TYPING)])
    stolen = bag_chunk(80, started_at_ns=TAKEOVER)
    ingest(client, owner_auth, [stolen])
    db.add(Feature(user_id=owner["user_id"], burst_id=stolen["burst_id"], window_n=50, category="office",
                   layout="en", started_at_ns=TAKEOVER, feature_version="v1", vector=[1.0]))
    db.add(Score(user_id=owner["user_id"], burst_id=stolen["burst_id"], window_n=50, score=1, risk=1, tier="high"))
    db.commit()
    return {"owner": owner, "owner_auth": owner_auth, "stolen": stolen["burst_id"]}


def enrol_intruder(client):
    intruder, auth = register(client, "P4")
    ingest(client, auth, [bag_chunk(90, started_at_ns=OWN_TYPING)])
    return intruder, auth


def record_session(settings):
    marked = record(settings.database_url, "P1", "P4", "2026-11-11 12:30", "2026-11-11 13:30", tz_offset_hours=0)
    assert marked.bursts_marked == 1


def purge(client, employee_id):
    return client.delete(f"/v1/users/{employee_id}/data?purge=true", headers=ADMIN)


def test_the_owner_can_be_purged(client, db, settings, people):
    intruder, _ = enrol_intruder(client)
    record_session(settings)
    assert purge(client, "P1").status_code == 200
    assert list(db.scalars(select(User.employee_id))) == ["P4"]
    assert count(db, TakeoverSession) == 0
    assert count(db, DigraphEvent) == count(db, DigraphEvent, DigraphEvent.user_id == intruder["user_id"]) == 90


def test_purging_the_intruder_also_removes_what_they_typed_on_the_owners_laptop(client, db, settings, people):
    enrol_intruder(client)
    record_session(settings)
    r = purge(client, "P4")
    assert r.status_code == 200
    assert (r.json()["deleted"]["bursts"], r.json()["deleted"]["takeover_sessions"]) == (2, 1)
    assert count(db, Burst, Burst.burst_id == people["stolen"]) == 0
    assert count(db, Feature) == count(db, Score) == count(db, TakeoverSession) == 0
    assert count(db, DigraphEvent) == 70                    # the owner's own typing is untouched
    assert count(db, Burst, Burst.user_id == people["owner"]["user_id"], Burst.takeover_session_id.is_(None)) == 1


def test_delete_my_data_covers_the_same_rows_for_the_intruder(client, db, settings, people):
    _, auth = enrol_intruder(client)
    record_session(settings)
    assert client.delete("/v1/users/me/data", headers=auth).status_code == 200
    assert count(db, DigraphEvent) == 70 and count(db, TakeoverSession) == 0


def test_a_session_recorded_before_the_intruder_enrolled_is_found_by_its_label(client, db, settings, people):
    record_session(settings)                                # P4 has no account yet, only the label is stored
    enrol_intruder(client)
    assert purge(client, "P4").status_code == 200
    assert count(db, DigraphEvent) == 70 and count(db, TakeoverSession) == 0
