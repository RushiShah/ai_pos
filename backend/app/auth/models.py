"""Global tables: sign-in happens before the tenant is known. Only app.auth touches them."""
from datetime import datetime
from uuid import UUID

from sqlalchemy import BigInteger, DateTime
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, IdMixin, now


class Identity(Base):
    __tablename__ = "identities"

    user_id: Mapped[UUID] = mapped_column(primary_key=True)
    tenant_id: Mapped[UUID]
    email: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str | None]
    pin_hash: Mapped[str | None]
    till_pin: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    mfa_secret: Mapped[str | None]
    mfa_enabled: Mapped[bool] = mapped_column(default=False)
    mfa_last_step: Mapped[int | None] = mapped_column(BigInteger)


class SessionRow(IdMixin, Base):
    __tablename__ = "sessions"

    user_id: Mapped[UUID]
    tenant_id: Mapped[UUID]
    token_hash: Mapped[str]
    csrf_token: Mapped[str]
    ip: Mapped[str | None]
    user_agent: Mapped[str | None]
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LoginEvent(IdMixin, Base):
    __tablename__ = "login_events"

    tenant_id: Mapped[UUID | None]
    user_id: Mapped[UUID | None]
    email: Mapped[str]
    success: Mapped[bool]
    reason: Mapped[str | None]
    ip: Mapped[str | None]
    user_agent: Mapped[str | None]


class AuthToken(IdMixin, Base):
    __tablename__ = "auth_tokens"

    user_id: Mapped[UUID]
    tenant_id: Mapped[UUID]
    kind: Mapped[str]
    token_hash: Mapped[str]
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
