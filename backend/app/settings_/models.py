from typing import Any
from uuid import UUID

from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, TenantMixin


class SettingValue(TenantMixin, Base):
    __tablename__ = "setting_values"
    key: Mapped[str]
    scope_type: Mapped[str]
    scope_id: Mapped[UUID | None]
    value: Mapped[Any] = mapped_column(JSONB)
