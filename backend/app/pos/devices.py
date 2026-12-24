"""Till enrolment and the device token that stands in for a session when syncing."""
import hashlib
import secrets
from dataclasses import dataclass
from uuid import UUID

from fastapi import Request
from sqlalchemy import func, select

from app.core.db import session_scope
from app.core.errors import AppError
from app.org.models import Device


@dataclass(frozen=True)
class Till:
    tenant_id: UUID
    device_id: UUID
    register_id: UUID
    revoked: bool


def _digest(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def enrol(db, tenant_id: UUID, register_id: UUID, name: str) -> tuple[Device, str]:
    # one enrolment at a time per register, so device numbers never repeat
    db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(str(register_id), 0))))
    number = db.scalar(select(func.coalesce(func.max(Device.number), 0))
                       .where(Device.register_id == register_id)) + 1
    secret = secrets.token_urlsafe(32)
    device = Device(tenant_id=tenant_id, register_id=register_id, name=name, number=number,
                    device_code=f"TILL-{secrets.token_hex(4).upper()}", token_hash=_digest(secret))
    db.add(device)
    db.flush()
    return device, f"{tenant_id}.{secret}"


def identify(request: Request) -> Till:
    """A revoked device is still identified: its stored sales must not be lost. Callers check `revoked`."""
    tenant, _, secret = request.headers.get("x-device-token", "").partition(".")
    bad = AppError(401, "unknown_device", "This till is not enrolled")
    try:
        tenant_id = UUID(tenant)
    except ValueError:
        raise bad from None
    with session_scope(tenant_id) as db:
        device = db.scalar(select(Device).where(Device.token_hash == _digest(secret)))
        if device is None:
            raise bad
        return Till(tenant_id, device.id, device.register_id,
                    device.revoked_at is not None or device.archived_at is not None)
