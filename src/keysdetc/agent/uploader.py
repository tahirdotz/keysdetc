"""Batch upload of buffered chunks to the scoring server, with offline retry.

API contract (implemented by the server in phase 2, versioned under /v1):

  POST   /v1/devices/register   {enrollment_code, employee_id, hostname, agent_version}
                                -> {user_id, device_id, device_token}
  POST   /v1/ingest             Bearer device_token
                                {session_id, agent_version, chunks: [chunk, ...]}
                                -> {accepted, duplicates}     (idempotent on burst_id)
  DELETE /v1/users/me/data      Bearer device_token           ("delete my data")
"""
from __future__ import annotations

import gzip
import json
import logging
import random
import socket
import threading

import requests

from .. import __version__
from .config import AgentConfig
from .store import Store

log = logging.getLogger("keysdetc.upload")
TIMEOUT = (5, 30)


class Uploader:
    def __init__(self, cfg: AgentConfig, store: Store, session_id: str) -> None:
        self.cfg = cfg
        self.store = store
        self.session_id = session_id
        self.http = requests.Session()
        self.http.verify = cfg.tls_verify
        self.last_error: str = ""
        self.last_ok: float = 0.0

    @property
    def enabled(self) -> bool:
        return bool(self.cfg.server_url)

    def _url(self, path: str) -> str:
        return self.cfg.server_url.rstrip("/") + path

    def _auth(self) -> dict:
        dev = self.store.get_meta("device")
        return {"Authorization": f"Bearer {dev['device_token']}"}

    def ensure_registered(self) -> None:
        if self.store.get_meta("device"):
            return
        ident = self.store.get_meta("identity") or {}
        r = self.http.post(self._url("/v1/devices/register"), timeout=TIMEOUT, json={
            "enrollment_code": self.cfg.enrollment_code,
            "employee_id": ident.get("employee_id", ""),
            "hostname": socket.gethostname(),
            "agent_version": __version__,
        })
        r.raise_for_status()
        body = r.json()
        self.store.set_meta("device", {k: body[k] for k in ("user_id", "device_id", "device_token")})

    def delete_server_data(self) -> None:
        """Raises on failure; caller keeps a pending flag so we retry."""
        if not self.store.get_meta("device"):
            return
        r = self.http.delete(self._url("/v1/users/me/data"), headers=self._auth(), timeout=TIMEOUT)
        r.raise_for_status()

    def run_once(self) -> int:
        """Upload everything currently buffered. Returns number of chunks sent."""
        if self.store.get_meta("pending_server_delete"):
            self.delete_server_data()
            self.store.set_meta("pending_server_delete", False)
        self.ensure_registered()
        sent = 0
        while True:
            chunks = self.store.peek(self.cfg.upload_batch)
            if not chunks:
                break
            body = gzip.compress(json.dumps({
                "session_id": self.session_id,
                "agent_version": __version__,
                "chunks": chunks,
            }, separators=(",", ":")).encode())
            r = self.http.post(
                self._url("/v1/ingest"), data=body, timeout=TIMEOUT,
                headers={**self._auth(), "Content-Type": "application/json", "Content-Encoding": "gzip"},
            )
            if r.status_code == 401:
                # token revoked (e.g. after server-side data deletion): re-register next round
                self.store.set_meta("device", None)
            if r.status_code == 422:
                # the server will never accept this batch (schema mismatch): do not retry forever
                log.error("server rejected %d chunk(s) as invalid: %s", len(chunks), r.text[:300])
                self.store.add_stats({("-", "rejected_by_server"): len(chunks)})
                self.store.delete([c["burst_id"] for c in chunks])
                continue
            r.raise_for_status()
            self.store.delete([c["burst_id"] for c in chunks])
            sent += len(chunks)
        return sent

    def loop(self, stop: threading.Event, is_paused=lambda: False) -> None:
        import time
        delay = min(30, self.cfg.upload_interval_s)   # first attempt soon after start
        while not stop.wait(delay):
            delay = self.cfg.upload_interval_s
            if not self.enabled:
                continue
            try:
                n = self.run_once()
                self.last_ok, self.last_error, self._fails = time.time(), "", 0
                if n:
                    log.info("uploaded %d chunk(s)", n)
            except Exception as e:  # offline, DNS, TLS, 5xx ... keep data and retry
                self._fails = getattr(self, "_fails", 0) + 1
                self.last_error = f"{type(e).__name__}: {e}"[:200]
                delay = min(1800, self.cfg.upload_interval_s * 2 ** min(self._fails, 4))
                delay *= random.uniform(0.8, 1.2)
                log.warning("upload failed (%s); retry in %.0fs", self.last_error, delay)
