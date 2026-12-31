import uuid

import pytest
from fastapi.testclient import TestClient

from keysdetc.server.app import create_app
from keysdetc.server.config import Settings
from keysdetc.server.db import make_engine, make_session_factory, upgrade

ADMIN = {"X-API-Key": "admin-key-123"}


@pytest.fixture
def settings(tmp_path):
    return Settings(database_url=f"sqlite:///{tmp_path / 'server.db'}", admin_key=ADMIN["X-API-Key"],
                    enroll_min_keys=100)


@pytest.fixture
def app(settings):
    upgrade(settings.database_url)                 # the real Alembic migration, not create_all
    engine = make_engine(settings.database_url)
    yield create_app(settings, engine=engine)
    engine.dispose()


@pytest.fixture
def client(app):
    return TestClient(app)


@pytest.fixture
def db(app):
    with make_session_factory(app.state.engine)() as s:
        yield s


def enrollment_code(client, employee_id):
    r = client.post("/v1/enrollment-codes", headers=ADMIN, json={"employee_id": employee_id})
    assert r.status_code == 201, r.text
    return r.json()["enrollment_code"]


def register(client, employee_id="E1", hostname="pc-1"):
    r = client.post("/v1/devices/register", json={"enrollment_code": enrollment_code(client, employee_id),
                                                   "employee_id": employee_id, "hostname": hostname,
                                                   "agent_version": "0.1.0"})
    assert r.status_code == 200, r.text
    body = r.json()
    return body, {"Authorization": f"Bearer {body['device_token']}"}


def bag_chunk(n=70, category="office", started_at_ns=1_794_400_000_000_000_000, layout="en"):
    return {"format": "bag", "burst_id": str(uuid.uuid4()), "category": category, "layout": layout,
            "started_at_ns": started_at_ns, "n_keys": n + 1,
            "events": [[i % 15, (i + 1) % 15, 90_000_000 + i, 150_000_000 + i] for i in range(n)]}


def ingest(client, auth, chunks, session_id=None):
    return client.post("/v1/ingest", headers=auth,
                       json={"session_id": session_id or str(uuid.uuid4()), "agent_version": "0.1.0", "chunks": chunks})
