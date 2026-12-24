from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, TenantMixin


class Approval(TenantMixin, Base):
    __tablename__ = "approvals"
    requester_id: Mapped[UUID]
    action: Mapped[str]
    permission: Mapped[str]
    scope_type: Mapped[str]
    scope_id: Mapped[UUID | None]
    payload: Mapped[dict] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(default="pending")
    approver_id: Mapped[UUID | None]
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
