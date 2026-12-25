from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import Numeric
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, TenantMixin

Qty = Numeric(12, 3)


class StockMovement(TenantMixin, Base):
    __tablename__ = "stock_movements"
    product_id: Mapped[UUID]
    warehouse_id: Mapped[UUID]
    kind: Mapped[str]
    quantity: Mapped[Decimal] = mapped_column(Qty)  # signed: negative leaves the warehouse
    reason: Mapped[str]
    source_type: Mapped[str | None]
    source_id: Mapped[UUID | None]
    actor_id: Mapped[UUID]
    unit_cost: Mapped[Decimal | None] = mapped_column(Numeric(19, 4))  # what one was worth when it moved
    batch_id: Mapped[UUID | None]


class Batch(TenantMixin, Base):
    """A lot, or for serial-numbered goods a single unit."""
    __tablename__ = "batches"
    product_id: Mapped[UUID]
    code: Mapped[str]
    expiry: Mapped[date | None]


class ReorderRule(TenantMixin, Base):
    __tablename__ = "reorder_rules"
    product_id: Mapped[UUID]
    warehouse_id: Mapped[UUID]
    reorder_point: Mapped[Decimal] = mapped_column(Qty)
    reorder_quantity: Mapped[Decimal] = mapped_column(Qty)
    safety_stock: Mapped[Decimal] = mapped_column(Qty)
    bin: Mapped[str]


class Transfer(TenantMixin, Base):
    __tablename__ = "stock_transfers"
    number: Mapped[str]
    from_warehouse_id: Mapped[UUID]
    to_warehouse_id: Mapped[UUID]
    status: Mapped[str]  # requested, dispatched, received, cancelled
    lines: Mapped[list] = mapped_column(JSONB)
    note: Mapped[str]
    created_by: Mapped[UUID]
    dispatched_by: Mapped[UUID | None]
    received_by: Mapped[UUID | None]


class Count(TenantMixin, Base):
    __tablename__ = "stock_counts"
    number: Mapped[str]
    warehouse_id: Mapped[UUID]
    status: Mapped[str]  # open, review, posted, cancelled
    blind: Mapped[bool]
    lines: Mapped[list] = mapped_column(JSONB)
    created_by: Mapped[UUID]
    posted_by: Mapped[UUID | None]
