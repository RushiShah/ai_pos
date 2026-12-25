from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, TenantMixin


class Restriction(TenantMixin, Base):
    __tablename__ = "product_restrictions"
    product_id: Mapped[UUID]
    min_age: Mapped[int]
    prescription_required: Mapped[bool]


class Recall(TenantMixin, Base):
    __tablename__ = "recalls"
    batch_id: Mapped[UUID]
    reason: Mapped[str]
    recalled_by: Mapped[UUID]
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
