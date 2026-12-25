from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, IdMixin, TenantMixin

When = DateTime(timezone=True)


class Admin(IdMixin, Base):
    __tablename__ = "platform_admins"
    email: Mapped[str]
    password_hash: Mapped[str]
    disabled: Mapped[bool] = mapped_column(default=False)


class AdminSession(IdMixin, Base):
    __tablename__ = "platform_sessions"
    admin_id: Mapped[UUID]
    token_hash: Mapped[str]
    csrf_token: Mapped[str]
    expires_at: Mapped[datetime] = mapped_column(When)


class PlatformEvent(IdMixin, Base):
    __tablename__ = "platform_audit"
    admin_id: Mapped[UUID | None]
    action: Mapped[str]
    tenant: Mapped[UUID | None]
    detail: Mapped[dict] = mapped_column(JSONB)


class Flag(Base):
    __tablename__ = "feature_flags"
    key: Mapped[str] = mapped_column(primary_key=True)
    enabled: Mapped[bool]


class SupportGrant(TenantMixin, Base):
    __tablename__ = "support_grants"
    granted_by: Mapped[UUID]
    reason: Mapped[str]
    expires_at: Mapped[datetime] = mapped_column(When)
    revoked_at: Mapped[datetime | None] = mapped_column(When)


class Ticket(TenantMixin, Base):
    __tablename__ = "support_tickets"
    subject: Mapped[str]
    status: Mapped[str]
    opened_by: Mapped[UUID]
    messages: Mapped[list] = mapped_column(JSONB)


class PlatformSetting(Base):
    __tablename__ = "platform_settings"
    key: Mapped[str] = mapped_column(primary_key=True)
    value: Mapped[str]
