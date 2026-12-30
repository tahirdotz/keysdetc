"""ASGI middleware: transparently decompress `Content-Encoding: gzip` request bodies."""
from __future__ import annotations

import zlib


class GzipRequestMiddleware:
    def __init__(self, app, max_bytes: int = 20_000_000) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = dict(scope["headers"])
        if headers.get(b"content-encoding", b"").lower() != b"gzip":
            return await self.app(scope, receive, send)

        raw = bytearray()
        while True:
            msg = await receive()
            if msg["type"] == "http.disconnect":
                return
            raw += msg.get("body", b"")
            if len(raw) > self.max_bytes:
                return await self._reject(send, 413, b"request too large")
            if not msg.get("more_body"):
                break
        try:
            d = zlib.decompressobj(16 + zlib.MAX_WBITS)
            body = d.decompress(bytes(raw), self.max_bytes + 1)
            if len(body) > self.max_bytes or d.unconsumed_tail:
                return await self._reject(send, 413, b"request too large")
        except zlib.error:
            return await self._reject(send, 400, b"invalid gzip body")

        scope = dict(scope)
        scope["headers"] = [(k, v) for k, v in scope["headers"] if k not in (b"content-encoding", b"content-length")]
        scope["headers"].append((b"content-length", str(len(body)).encode()))
        sent = False

        async def replay():
            nonlocal sent
            if sent:
                return await receive()
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}

        await self.app(scope, replay, send)

    @staticmethod
    async def _reject(send, status: int, text: bytes):
        await send({"type": "http.response.start", "status": status,
                    "headers": [(b"content-type", b"text/plain"), (b"content-length", str(len(text)).encode())]})
        await send({"type": "http.response.body", "body": text})
