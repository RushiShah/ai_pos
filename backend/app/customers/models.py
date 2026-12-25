from datetime import datetime

from sqlalchemy import DateTime
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, TenantMixin


class Customer(TenantMixin, Base):
    __tablename__ = "customers"
    name: Mapped[str]
    phone: Mapped[str | None]
    email: Mapped[str | None]
    tax_number: Mapped[str | None]
    address: Mapped[str | None]
    price_group: Mapped[str | None]
    tax_exempt: Mapped[bool] = mapped_column(default=False)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
