from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, TenantMixin


class PortalLink(TenantMixin, Base):
    __tablename__ = "portal_links"
    kind: Mapped[str]  # customer, supplier
    subject_id: Mapped[UUID]
    token_hash: Mapped[str]
    branch_id: Mapped[UUID | None]  # where a customer's orders go
    created_by: Mapped[UUID]
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
