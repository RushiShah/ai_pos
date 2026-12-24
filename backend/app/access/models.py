from datetime import datetime
from uuid import UUID

from sqlalchemy import ARRAY, DateTime, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, TenantMixin


class Role(TenantMixin, Base):
    __tablename__ = "roles"
    name: Mapped[str]
    permissions: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    is_template: Mapped[bool] = mapped_column(default=False)


class RoleAssignment(TenantMixin, Base):
    __tablename__ = "role_assignments"
    user_id: Mapped[UUID]
    role_id: Mapped[UUID]
    scope_type: Mapped[str]
    scope_id: Mapped[UUID | None]
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
