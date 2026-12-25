from decimal import Decimal
from uuid import UUID

from sqlalchemy import Numeric
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, TenantMixin
from app.payments.models import Money


class Return(TenantMixin, Base):
    """Goods taken back against a sale: its own numbered record. The sale is never changed."""
    __tablename__ = "returns"
    branch_id: Mapped[UUID]
    register_id: Mapped[UUID]
    sale_id: Mapped[UUID]
    sequence: Mapped[int]
    number: Mapped[str]
    cashier_id: Mapped[UUID]
    approved_by: Mapped[UUID | None]
    shift_id: Mapped[UUID | None]
    total: Mapped[Decimal] = mapped_column(Money)
    reason: Mapped[str]
    exchange_sale_id: Mapped[UUID | None]


class ReturnLine(TenantMixin, Base):
    __tablename__ = "return_lines"
    return_id: Mapped[UUID]
    line: Mapped[int]  # position on the original sale
    product_id: Mapped[UUID]
    name: Mapped[str]
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    amount: Mapped[Decimal] = mapped_column(Money)
    disposition: Mapped[str]
