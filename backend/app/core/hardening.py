"""Headers, request IDs, size limits and one structured log line per request."""
import json
import logging
import re
import time
import uuid

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse

from app.core import monitoring

MAX_BODY = 5_000_000
log = logging.getLogger("pos.request")
_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")
_TRACE = re.compile(r"^00-([0-9a-f]{32})-[0-9a-f]{16}-([0-9a-f]{2})$")


class _TooLarge(Exception):
    pass


class Hardening:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = Headers(scope=scope)
        given = headers.get("x-request-id", "")
        request_id = given if _ID.match(given) else uuid.uuid4().hex
        path, started, seen, status = scope["path"], time.monotonic(), 0, 500
        # W3C trace context: join the caller's trace, or start one
        incoming = _TRACE.match(headers.get("traceparent", ""))
        trace_id, flags = incoming.groups() if incoming else (uuid.uuid4().hex, "01")
        traceparent = f"00-{trace_id}-{uuid.uuid4().hex[:16]}-{flags}"

        async def limited():
            nonlocal seen
            message = await receive()
            seen += len(message.get("body", b""))
            if seen > MAX_BODY:
                raise _TooLarge
            return message

        async def stamped(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                reply = MutableHeaders(scope=message)
                reply["X-Request-ID"] = request_id
                reply["traceparent"] = traceparent
                reply.setdefault("X-Content-Type-Options", "nosniff")
                reply.setdefault("X-Frame-Options", "DENY")
                reply.setdefault("Referrer-Policy", "no-referrer")
                reply.setdefault("Cache-Control", "no-store")
                if not path.endswith("/docs"):  # the API documentation page loads its own scripts
                    reply.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
            await send(message)

        too_large = JSONResponse({"error": {"code": "too_large", "message": "That is too much to send at once",
                                            "details": None}}, status_code=413)
        try:
            if int(headers.get("content-length") or 0) > MAX_BODY:
                await too_large(scope, receive, stamped)
            else:
                await self.app(scope, limited, stamped)
        except _TooLarge:
            await too_large(scope, receive, stamped)
        except Exception as error:
            monitoring.failed(error, path, request_id)
            raise
        finally:
            took = time.monotonic() - started
            monitoring.count(scope["method"], status, took)
            # the path only: never the query string, headers or body, which may hold personal data or secrets
            log.info(json.dumps({"request_id": request_id, "trace_id": trace_id, "method": scope["method"],
                                 "path": path, "status": status, "ms": int(took * 1000)}))
