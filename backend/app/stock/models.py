from decimal import Decimal
from uuid import UUID

from sqlalchemy import Numeric
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, TenantMixin


class StockMovement(TenantMixin, Base):
    __tablename__ = "stock_movements"
    product_id: Mapped[UUID]
    warehouse_id: Mapped[UUID]
    kind: Mapped[str]
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3))  # signed: negative leaves the warehouse
    reason: Mapped[str]
    source_type: Mapped[str | None]
    source_id: Mapped[UUID | None]
    actor_id: Mapped[UUID]
