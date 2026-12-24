from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import DateTime
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.ids import new_id


def now() -> datetime:
    return datetime.now(timezone.utc)


class IdMixin:
    id: Mapped[UUID] = mapped_column(primary_key=True, default=new_id)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class TenantMixin(IdMixin):
    tenant_id: Mapped[UUID] = mapped_column(index=True)


__all__ = ["Base", "IdMixin", "TenantMixin", "now"]
