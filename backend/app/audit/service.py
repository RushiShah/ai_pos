from uuid import UUID

from fastapi.encoders import jsonable_encoder
from sqlalchemy.orm import Session

from app.audit.models import AuditEvent

SENSITIVE = ("password", "secret", "token", "pin")


def _sensitive(key: str) -> bool:
    # match whole words, so "pin" does not catch "shipping"
    words = key.lower().split("_")
    return any(s in words for s in SENSITIVE)


def redact(value):
    if isinstance(value, dict):
        return {k: "[redacted]" if _sensitive(str(k)) else redact(v) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value


def record(db: Session, *, tenant_id: UUID, actor_id: UUID | None, action: str, entity_type: str,
           entity_id: UUID | None, before: dict | None = None, after: dict | None = None,
           ip: str | None = None) -> None:
    """Add an audit entry to the caller's transaction."""
    db.add(AuditEvent(
        tenant_id=tenant_id, actor_id=actor_id, action=action, entity_type=entity_type, entity_id=entity_id,
        before=redact(jsonable_encoder(before)) if before is not None else None,
        after=redact(jsonable_encoder(after)) if after is not None else None,
        ip=ip,
    ))
