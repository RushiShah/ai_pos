from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, TenantMixin


class Notification(TenantMixin, Base):
    __tablename__ = "notifications"
    user_id: Mapped[UUID]
    kind: Mapped[str]
    title: Mapped[str]
    body: Mapped[str]
    link: Mapped[str]
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    dedupe: Mapped[str | None]


class Preference(TenantMixin, Base):
    __tablename__ = "notification_preferences"
    user_id: Mapped[UUID]
    choices: Mapped[dict] = mapped_column(JSONB)


class Template(TenantMixin, Base):
    __tablename__ = "message_templates"
    key: Mapped[str]
    language: Mapped[str]
    subject: Mapped[str]
    body: Mapped[str]


class Message(TenantMixin, Base):
    """Everything sent to a customer, and whether it went."""
    __tablename__ = "message_log"
    channel: Mapped[str]
    recipient: Mapped[str]
    subject: Mapped[str]
    body: Mapped[str]
    status: Mapped[str]
    attempts: Mapped[int]
    error: Mapped[str]
