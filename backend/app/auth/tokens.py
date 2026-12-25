"""Single-use emailed tokens for invitations and password resets."""
from datetime import timedelta
from uuid import UUID

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.auth import service
from app.auth.models import AuthToken
from app.core.errors import AppError
from app.core.model import now

LIFETIME = {"invite": timedelta(days=7), "reset": timedelta(hours=1), "signin": timedelta(minutes=15)}


def issue(db: Session, user_id: UUID, tenant_id: UUID, kind: str) -> str:
    token = service.new_token()
    db.add(AuthToken(user_id=user_id, tenant_id=tenant_id, kind=kind, token_hash=service.digest(token),
                     expires_at=now() + LIFETIME[kind]))
    return token


def redeem(db: Session, token: str, kind: str) -> AuthToken:
    """Mark the token used; the single UPDATE means two requests cannot both win."""
    row = db.scalar(update(AuthToken).where(
        AuthToken.token_hash == service.digest(token), AuthToken.kind == kind,
        AuthToken.used_at.is_(None), AuthToken.expires_at > now(),
    ).values(used_at=now()).returning(AuthToken))
    return row or invalid()


def invalid():
    raise AppError(400, "invalid_token", "This link is no longer valid. Ask for a new one.")
