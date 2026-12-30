import gzip
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from keysdetc.agent.config import AgentConfig
from keysdetc.agent.store import Store
from keysdetc.agent.uploader import Uploader

KEY = b"\x07" * 32


def chunk(i):
    return {"format": "bag", "burst_id": f"b{i}", "category": "other", "layout": "en",
            "started_at_ns": 0, "n_keys": 3, "events": [[1, 2, 3, 4]]}


def test_store_roundtrip_order_and_delete(tmp_path):
    s = Store(tmp_path, key=KEY)
    for i in range(5):
        s.add(chunk(i))
    s.add(chunk(0))                                    # duplicate id ignored
    assert s.count() == 5
    assert [c["burst_id"] for c in s.peek(3)] == ["b0", "b1", "b2"]
    s.delete(["b0", "b1"])
    assert [c["burst_id"] for c in s.peek(10)] == ["b2", "b3", "b4"]


def test_store_caps_rows_dropping_oldest(tmp_path):
    s = Store(tmp_path, key=KEY, max_rows=3)
    for i in range(6):
        s.add(chunk(i))
    assert [c["burst_id"] for c in s.peek(10)] == ["b3", "b4", "b5"]


def test_meta_stats_and_wipe(tmp_path):
    s = Store(tmp_path, key=KEY)
    s.set_meta("identity", {"employee_id": "E1"})
    s.add_stats({("office", "keys"): 10})
    s.add_stats({("office", "keys"): 5})
    s.add(chunk(1))
    assert s.stats() == {("office", "keys"): 15}
    s.wipe_data()
    assert s.count() == 0 and s.stats() == {}
    assert s.get_meta("identity") == {"employee_id": "E1"}     # consent record survives
    assert s.get_meta("missing", 42) == 42


def test_key_file_created_and_reused(tmp_path):
    a = Store(tmp_path)
    a.add(chunk(1))
    a.close()
    assert (tmp_path / "key.bin").exists()
    assert Store(tmp_path).peek(1)[0]["burst_id"] == "b1"


class _Server:
    def __init__(self):
        self.ingested, self.fail, self.deleted, self.registrations = [], False, 0, 0
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _reply(self, code, obj=None):
                data = json.dumps(obj or {}).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                if outer.fail:
                    return self._reply(503)
                if self.path == "/v1/devices/register":
                    outer.registrations += 1
                    assert json.loads(body)["enrollment_code"] == "code"
                    return self._reply(200, {"user_id": 1, "device_id": 2, "device_token": "tok"})
                assert self.headers["Authorization"] == "Bearer tok"
                payload = json.loads(gzip.decompress(body))
                outer.ingested += [c["burst_id"] for c in payload["chunks"]]
                self._reply(200, {"accepted": len(payload["chunks"]), "duplicates": 0})

            def do_DELETE(self):
                if outer.fail:
                    return self._reply(503)
                outer.deleted += 1
                self._reply(200)

        self.httpd = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.httpd.server_port}"


@pytest.fixture
def server():
    s = _Server()
    yield s
    s.httpd.shutdown()


def test_upload_registers_batches_and_clears_buffer(tmp_path, server):
    store = Store(tmp_path, key=KEY)
    store.set_meta("identity", {"employee_id": "E1"})
    for i in range(5):
        store.add(chunk(i))
    up = Uploader(AgentConfig(server_url=server.url, enrollment_code="code", upload_batch=2), store, "sess")
    assert up.run_once() == 5
    assert server.ingested == ["b0", "b1", "b2", "b3", "b4"]
    assert store.count() == 0
    store.add(chunk(9))
    up.run_once()
    assert server.registrations == 1                   # token reused


def test_offline_keeps_data_and_retries_later(tmp_path, server):
    store = Store(tmp_path, key=KEY)
    for i in range(3):
        store.add(chunk(i))
    up = Uploader(AgentConfig(server_url=server.url, enrollment_code="code"), store, "sess")
    server.fail = True
    with pytest.raises(Exception):
        up.run_once()
    assert store.count() == 3                          # nothing lost
    server.fail = False
    assert up.run_once() == 3 and store.count() == 0


def test_unreachable_server_raises_and_keeps_data(tmp_path):
    store = Store(tmp_path, key=KEY)
    store.add(chunk(1))
    up = Uploader(AgentConfig(server_url="http://127.0.0.1:9", enrollment_code="code"), store, "sess")
    with pytest.raises(Exception):
        up.run_once()
    assert store.count() == 1


def test_pending_server_delete_runs_before_any_upload(tmp_path, server):
    store = Store(tmp_path, key=KEY)
    up = Uploader(AgentConfig(server_url=server.url, enrollment_code="code"), store, "sess")
    up.run_once()                                      # registers
    store.set_meta("pending_server_delete", True)
    store.add(chunk(1))
    server.fail = True
    with pytest.raises(Exception):
        up.run_once()
    assert server.deleted == 0 and store.count() == 1
    server.fail = False
    up.run_once()
    assert server.deleted == 1 and server.ingested == ["b1"]
    assert store.get_meta("pending_server_delete") is False
