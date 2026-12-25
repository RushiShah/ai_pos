"""Telling other systems what happened: signed, retried, and never able to call into our own network."""
import hashlib
import hmac
import http.client
import ipaddress
import json
import socket
import ssl
import time
from datetime import timedelta
from urllib.parse import urlsplit
from uuid import UUID

from fastapi.encoders import jsonable_encoder
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import breaker
from app.core.db import session_scope
from app.core.model import now
from app.integrations.models import Delivery, Webhook

EVENTS = ("sale.completed", "order.created", "order.status")
BACKOFF = (1, 5, 30, 120, 720)  # minutes


def check_address(url: str) -> tuple[str, str, int, str]:
    """(scheme, host, port, ip) for an address on the public internet; ValueError otherwise."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username:
        raise ValueError("Give a web address starting with https://")
    port = parts.port or (443 if parts.scheme == "https" else 80)
    try:
        found = socket.getaddrinfo(parts.hostname, port, type=socket.SOCK_STREAM)
    except OSError:
        raise ValueError("That host name cannot be found") from None
    addresses = [ipaddress.ip_address(info[4][0].split("%")[0]) for info in found]
    if not all(a.is_global and not a.is_multicast for a in addresses):
        raise ValueError("The address must be on the public internet")
    return parts.scheme, parts.hostname, port, str(addresses[0])


def _post(url: str, body: bytes, headers: dict) -> int:
    """Connect to the address that was checked, so a name cannot change its mind in between. No redirects."""
    scheme, host, port, ip = check_address(url)
    parts = urlsplit(url)
    sock = socket.create_connection((ip, port), timeout=10)
    if scheme == "https":
        sock = ssl.create_default_context().wrap_socket(sock, server_hostname=host)
    connection = http.client.HTTPConnection(host, port, timeout=10)
    connection.sock = sock
    try:
        path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        connection.request("POST", path, body, headers)
        return connection.getresponse().status
    finally:
        connection.close()


transport = _post


def emit(db: Session, tenant_id: UUID, event: str, data: dict) -> None:
    """Queued with the work that caused it, so nothing is announced that was rolled back."""
    for hook in db.scalars(select(Webhook).where(Webhook.active)):
        if event in hook.events:
            db.add(Delivery(tenant_id=tenant_id, webhook_id=hook.id, event=event, status="pending", attempts=0,
                            next_at=now(), error="", payload=jsonable_encoder(data)))


def run(tenant_id: UUID, limit: int = 100) -> int:
    delivered = 0
    with session_scope(tenant_id) as db:
        rows = db.scalars(select(Delivery).where(Delivery.status.in_(("pending", "retrying")), Delivery.next_at <= now())
                          .order_by(Delivery.created_at).limit(limit).with_for_update(skip_locked=True)).all()
        for d in rows:
            hook = db.get(Webhook, d.webhook_id)
            if hook is None or not hook.active:
                d.status, d.error = "failed", "The webhook was removed or switched off"
                continue
            if not breaker.allow(f"webhook:{hook.id}"):  # it has been failing: leave it in peace for a while
                continue
            body = json.dumps({"id": str(d.id), "event": d.event, "data": d.payload}).encode()
            stamp = int(time.time())
            mac = hmac.new(hook.secret.encode(), f"{stamp}.".encode() + body, hashlib.sha256).hexdigest()
            d.attempts += 1
            try:
                d.response_code = transport(hook.url, body, {
                    "Content-Type": "application/json", "User-Agent": "pos-webhooks", "X-Event": d.event,
                    "X-Delivery": str(d.id), "X-Signature": f"t={stamp},v1={mac}"})
                d.error = "" if 200 <= d.response_code < 300 else f"Replied {d.response_code}"
            except Exception as error:
                d.response_code, d.error = None, str(error)[:300]
            breaker.record(f"webhook:{hook.id}", not d.error)
            if not d.error:
                d.status, delivered = "delivered", delivered + 1
            elif d.attempts > len(BACKOFF):
                d.status = "failed"
            else:
                d.status, d.next_at = "retrying", now() + timedelta(minutes=BACKOFF[d.attempts - 1])
    return delivered
