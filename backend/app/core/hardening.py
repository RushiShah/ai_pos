"""Headers, request IDs, size limits and one structured log line per request."""
import json
import logging
import re
import time
import uuid

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse

MAX_BODY = 5_000_000
log = logging.getLogger("pos.request")
_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")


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
        finally:
            # the path only: never the query string, headers or body, which may hold personal data or secrets
            log.info(json.dumps({"request_id": request_id, "method": scope["method"], "path": path,
                                 "status": status, "ms": int((time.monotonic() - started) * 1000)}))
