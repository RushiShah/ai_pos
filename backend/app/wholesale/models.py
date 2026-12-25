from decimal import Decimal
from uuid import UUID

from sqlalchemy import Numeric
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, TenantMixin


class Minimum(TenantMixin, Base):
    __tablename__ = "order_minimums"
    product_id: Mapped[UUID]
    customer_group: Mapped[str | None]  # none: every trade order
    min_quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3))


class Terms(TenantMixin, Base):
    __tablename__ = "customer_terms"
    customer_id: Mapped[UUID]
    terms_days: Mapped[int]


class TradeOrder(TenantMixin, Base):
    __tablename__ = "trade_orders"
    number: Mapped[str]
    branch_id: Mapped[UUID]
    customer_id: Mapped[UUID]
    salesperson_id: Mapped[UUID]
    lines: Mapped[list] = mapped_column(JSONB)  # id, product_id, name, quantity, delivered, unit_price
    status: Mapped[str]
    note: Mapped[str]


class DeliveryNote(TenantMixin, Base):
    __tablename__ = "delivery_notes"
    order_id: Mapped[UUID]
    number: Mapped[str]
    lines: Mapped[list] = mapped_column(JSONB)
    document_id: Mapped[UUID]
    text: Mapped[str]
