"""Stands in for the outside services. Nothing leaves the server; a real adapter replaces `call` per service."""
import hashlib

from app.core.config import settings


class Unavailable(Exception):
    pass


def call(connection, request: str) -> str:
    """A made-up receipt for the request, the same for the same request."""
    if settings.production:
        raise Unavailable("No connection to this service is set up")
    if connection.behaves == "down":
        raise Unavailable(f"{connection.name} is not answering (simulated)")
    return "SIM-" + hashlib.sha256(f"{connection.id}:{request}".encode()).hexdigest()[:12].upper()
