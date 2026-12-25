from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, TenantMixin


class AiRequest(TenantMixin, Base):
    __tablename__ = "ai_requests"
    user_id: Mapped[UUID]
    question: Mapped[str]
    tool: Mapped[str]
    provider: Mapped[str]
    prompt_version: Mapped[str]
    tokens: Mapped[int]
    latency_ms: Mapped[int]
    helpful: Mapped[bool | None]
    comment: Mapped[str] = mapped_column(default="")


class AiAction(TenantMixin, Base):
    __tablename__ = "ai_actions"
    kind: Mapped[str]
    payload: Mapped[dict] = mapped_column(JSONB)
    preview: Mapped[str]
    status: Mapped[str]
    requested_by: Mapped[UUID]
    decided_by: Mapped[UUID | None]
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    result: Mapped[str] = mapped_column(default="")
