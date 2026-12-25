from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import ARRAY, DateTime, Numeric, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, TenantMixin


class Sale(TenantMixin, Base):
    """A completed sale, exactly as the till made it. Never updated."""
    __tablename__ = "sales"
    number: Mapped[str]
    branch_id: Mapped[UUID]
    register_id: Mapped[UUID]
    device_id: Mapped[UUID]
    cashier_id: Mapped[UUID]
    customer_id: Mapped[UUID | None]
    sold_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    currency: Mapped[str]
    total: Mapped[Decimal] = mapped_column(Numeric(19, 4))
    tendered: Mapped[Decimal] = mapped_column(Numeric(19, 4))
    flags: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    payload: Mapped[dict] = mapped_column(JSONB)
    payload_hash: Mapped[str]
    shift_id: Mapped[UUID | None]


class SaleLine(TenantMixin, Base):
    __tablename__ = "sale_lines"
    sale_id: Mapped[UUID]
    product_id: Mapped[UUID]
    name: Mapped[str]
    sku: Mapped[str | None]
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    unit_price: Mapped[Decimal] = mapped_column(Numeric(19, 4))
    discount: Mapped[Decimal] = mapped_column(Numeric(19, 4))
    components: Mapped[list] = mapped_column(JSONB)


class SaleNote(TenantMixin, Base):
    """Later facts about a sale: a resolution, or a conflicting resend."""
    __tablename__ = "sale_notes"
    sale_id: Mapped[UUID]
    kind: Mapped[str]
    actor_id: Mapped[UUID | None]
    detail: Mapped[dict] = mapped_column(JSONB)


class Cancellation(TenantMixin, Base):
    """A basket thrown away at a till, and why."""
    __tablename__ = "cancellations"
    branch_id: Mapped[UUID]
    device_id: Mapped[UUID]
    cashier_id: Mapped[UUID]
    cancelled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str]
    total: Mapped[Decimal] = mapped_column(Numeric(19, 4))
    lines: Mapped[list] = mapped_column(JSONB)


class SalesDocument(TenantMixin, Base):
    """A quote or a sales order: a price offered, not yet a sale."""
    __tablename__ = "sales_documents"
    kind: Mapped[str]
    sequence: Mapped[int]
    number: Mapped[str]
    branch_id: Mapped[UUID]
    cashier_id: Mapped[UUID]
    customer_id: Mapped[UUID | None]
    status: Mapped[str] = mapped_column(default="open")
    lines: Mapped[list] = mapped_column(JSONB)
    total: Mapped[Decimal] = mapped_column(Numeric(19, 4))
    note: Mapped[str]
    sale_id: Mapped[UUID | None]
    salesperson_id: Mapped[UUID | None]


class Invoice(TenantMixin, Base):
    __tablename__ = "invoices"
    legal_entity_id: Mapped[UUID]
    sequence: Mapped[int]
    number: Mapped[str]
    sale_id: Mapped[UUID]
    buyer: Mapped[dict] = mapped_column(JSONB)
    text: Mapped[str]
