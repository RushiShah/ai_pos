from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, TenantMixin


class Settlement(TenantMixin, Base):
    __tablename__ = "consignment_settlements"
    supplier_id: Mapped[UUID]
    through: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # sales up to here are on an invoice
    invoice_id: Mapped[UUID]
