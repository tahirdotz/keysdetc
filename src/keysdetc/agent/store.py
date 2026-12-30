"""Local encrypted buffer (SQLite).

Each chunk is one row; the payload is zlib(JSON) sealed with AES-256-GCM.
The AES key lives in key.bin, wrapped with Windows DPAPI (bound to the
Windows user account). On non-Windows dev machines it is a 0600 file.
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import threading
import time
import zlib
from pathlib import Path
from typing import Optional

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_SCHEMA = """
CREATE TABLE IF NOT EXISTS outbox (
    burst_id   TEXT PRIMARY KEY,
    created_at INTEGER NOT NULL,
    payload    BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS meta  (key TEXT PRIMARY KEY, value BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS stats (category TEXT, metric TEXT, value INTEGER NOT NULL,
                                  PRIMARY KEY (category, metric));
"""


def load_or_create_key(data_dir: Path) -> bytes:
    path = data_dir / "key.bin"
    win = sys.platform == "win32"
    if win:
        from .win import dpapi
    if path.exists():
        raw = path.read_bytes()
        return dpapi.unprotect(raw) if win else raw
    key = AESGCM.generate_key(256)
    data_dir.mkdir(parents=True, exist_ok=True)
    if win:
        path.write_bytes(dpapi.protect(key))
    else:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(key)
    return key


class Store:
    def __init__(self, data_dir: Path, key: Optional[bytes] = None, max_rows: int = 50_000) -> None:
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._aes = AESGCM(key or load_or_create_key(self.data_dir))
        self._max_rows = max_rows
        self._lock = threading.Lock()
        self.db_path = self.data_dir / "buffer.db"
        self._db = sqlite3.connect(self.db_path, check_same_thread=False, isolation_level=None)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA secure_delete=ON")
        self._db.executescript(_SCHEMA)

    # ------------------------------------------------------------- crypto
    def _seal(self, obj, aad: str) -> bytes:
        nonce = os.urandom(12)
        data = zlib.compress(json.dumps(obj, separators=(",", ":")).encode())
        return nonce + self._aes.encrypt(nonce, data, aad.encode())

    def _open(self, blob: bytes, aad: str):
        return json.loads(zlib.decompress(self._aes.decrypt(blob[:12], blob[12:], aad.encode())))

    # ------------------------------------------------------------- outbox
    def add(self, chunk: dict) -> None:
        bid = chunk["burst_id"]
        with self._lock:
            self._db.execute(
                "INSERT OR IGNORE INTO outbox VALUES (?,?,?)",
                (bid, int(time.time()), self._seal(chunk, bid)),
            )
            # bound disk use when the server is unreachable for a long time
            self._db.execute(
                "DELETE FROM outbox WHERE burst_id IN (SELECT burst_id FROM outbox "
                "ORDER BY created_at DESC, rowid DESC LIMIT -1 OFFSET ?)",
                (self._max_rows,),
            )

    def peek(self, n: int) -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                "SELECT burst_id, payload FROM outbox ORDER BY created_at, rowid LIMIT ?", (n,)
            ).fetchall()
        return [self._open(p, bid) for bid, p in rows]

    def delete(self, burst_ids: list[str]) -> None:
        with self._lock:
            self._db.executemany("DELETE FROM outbox WHERE burst_id=?", [(b,) for b in burst_ids])

    def count(self) -> int:
        with self._lock:
            return self._db.execute("SELECT COUNT(*) FROM outbox").fetchone()[0]

    # --------------------------------------------------------------- meta
    def set_meta(self, key: str, value) -> None:
        with self._lock:
            self._db.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (key, self._seal(value, "meta:" + key)))

    def get_meta(self, key: str, default=None):
        with self._lock:
            row = self._db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return self._open(row[0], "meta:" + key) if row else default

    # -------------------------------------------------------------- stats
    def add_stats(self, counters: dict) -> None:
        """counters: {(category, metric): n} - counts only, nothing sensitive."""
        with self._lock:
            self._db.executemany(
                "INSERT INTO stats VALUES (?,?,?) ON CONFLICT(category, metric) "
                "DO UPDATE SET value = value + excluded.value",
                [(c, m, n) for (c, m), n in counters.items()],
            )

    def stats(self) -> dict:
        with self._lock:
            rows = self._db.execute("SELECT category, metric, value FROM stats").fetchall()
        return {(c, m): v for c, m, v in rows}

    # ------------------------------------------------------------- delete
    def wipe_data(self) -> None:
        """'Delete my data': remove every buffered chunk and all counters."""
        with self._lock:
            self._db.execute("DELETE FROM outbox")
            self._db.execute("DELETE FROM stats")
            self._db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            self._db.execute("VACUUM")

    def close(self) -> None:
        with self._lock:
            self._db.close()
