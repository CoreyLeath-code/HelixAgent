"""Single-process admission and bounded ASGI request-body buffering."""

from __future__ import annotations

import os
import threading
from contextlib import contextmanager

from fastapi import HTTPException
from prometheus_client import Counter, Gauge
from starlette.responses import JSONResponse

ADMITTED = Gauge("helixagent_execution_admitted", "Admitted API operations")
REJECTED = Counter("helixagent_admission_rejected", "Rejected API operations")


class Admission:
    def __init__(self, limit: int | None = None) -> None:
        capacity = int(os.getenv("HELIXAGENT_API_CAPACITY", "8")) if limit is None else limit
        if not 1 <= capacity <= 32:
            raise ValueError("API capacity must be between 1 and 32")
        self._slots = threading.BoundedSemaphore(capacity)

    @contextmanager
    def reserve(self):
        if not self._slots.acquire(blocking=False):
            REJECTED.inc()
            raise HTTPException(
                status_code=503, detail="Execution capacity exhausted",
                headers={"Retry-After": "1"},
            )
        ADMITTED.inc()
        try:
            yield
        finally:
            ADMITTED.dec()
            self._slots.release()


class BodyLimitMiddleware:
    """Limit actual POST body bytes, including chunked/missing-length requests."""

    def __init__(self, app, max_bytes: int = 32768) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "POST":
            await self.app(scope, receive, send)
            return

        async def reject(code, detail):
            await JSONResponse({"detail": detail}, status_code=code)(scope, receive, send)

        lengths = [v for k, v in scope["headers"] if k == b"content-length"]
        if lengths:
            if len(lengths) != 1 or not lengths[0].isdigit() or len(lengths[0]) > 18:
                await reject(400, "Invalid content length")
                return
            if int(lengths[0]) > self.max_bytes:
                await reject(413, "Request body too large")
                return

        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > self.max_bytes:
                await reject(413, "Request body too large")
                return
            body.extend(chunk)
            if not message.get("more_body", False):
                break

        delivered = False

        async def bounded_receive():
            nonlocal delivered
            if delivered:
                return await receive()
            delivered = True
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        await self.app(scope, bounded_receive, send)
