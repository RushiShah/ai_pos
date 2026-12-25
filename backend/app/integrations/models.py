from datetime import datetime
from uuid import UUID

from sqlalchemy import ARRAY, BigInteger, DateTime, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, TenantMixin

When = DateTime(timezone=True)


class ApiKey(TenantMixin, Base):
    __tablename__ = "api_keys"
    name: Mapped[str]
    prefix: Mapped[str]
    secret_hash: Mapped[str]
    scopes: Mapped[list[str]] = mapped_column(ARRAY(Text))
    sandbox: Mapped[bool]
    created_by: Mapped[UUID]
    revoked_at: Mapped[datetime | None] = mapped_column(When)
    last_used_at: Mapped[datetime | None] = mapped_column(When)
    calls: Mapped[int] = mapped_column(BigInteger, default=0)


class Webhook(TenantMixin, Base):
    __tablename__ = "webhooks"
    url: Mapped[str]
    events: Mapped[list[str]] = mapped_column(ARRAY(Text))
    secret: Mapped[str]
    active: Mapped[bool]


class Delivery(TenantMixin, Base):
    __tablename__ = "webhook_deliveries"
    webhook_id: Mapped[UUID]
    event: Mapped[str]
    payload: Mapped[dict] = mapped_column(JSONB)
    status: Mapped[str]  # pending, retrying, delivered, failed
    attempts: Mapped[int]
    next_at: Mapped[datetime] = mapped_column(When)
    response_code: Mapped[int | None]
    error: Mapped[str]
