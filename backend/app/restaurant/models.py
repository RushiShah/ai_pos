from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import ARRAY, DateTime, Numeric, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, TenantMixin

When = DateTime(timezone=True)


class DiningTable(TenantMixin, Base):
    __tablename__ = "dining_tables"
    branch_id: Mapped[UUID]
    area: Mapped[str]
    name: Mapped[str]
    seats: Mapped[int]
    archived: Mapped[bool] = mapped_column(default=False)


class ModifierGroup(TenantMixin, Base):
    __tablename__ = "modifier_groups"
    name: Mapped[str]
    min_select: Mapped[int]
    max_select: Mapped[int]
    option_ids: Mapped[list[UUID]] = mapped_column(ARRAY(Uuid))
    product_ids: Mapped[list[UUID]] = mapped_column(ARRAY(Uuid))


class Station(TenantMixin, Base):
    __tablename__ = "kitchen_stations"
    branch_id: Mapped[UUID]
    name: Mapped[str]
    category_ids: Mapped[list[UUID]] = mapped_column(ARRAY(Uuid))


class Ticket(TenantMixin, Base):
    """An open order: a table, or something to take away or deliver."""
    __tablename__ = "tickets"
    branch_id: Mapped[UUID]
    number: Mapped[str]
    order_type: Mapped[str]
    table_id: Mapped[UUID | None]
    server_id: Mapped[UUID]
    customer_id: Mapped[UUID | None]
    customer_name: Mapped[str]
    phone: Mapped[str]
    guests: Mapped[int]
    cancelled: Mapped[bool] = mapped_column(default=False)
    simulated: Mapped[bool]


class TicketItem(TenantMixin, Base):
    __tablename__ = "ticket_items"
    ticket_id: Mapped[UUID]
    product_id: Mapped[UUID]
    name: Mapped[str]
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    unit_price: Mapped[Decimal] = mapped_column(Numeric(19, 4))
    modifiers: Mapped[list] = mapped_column(JSONB)
    parent_item_id: Mapped[UUID | None]  # set on a modifier, which follows its dish
    note: Mapped[str]
    station_id: Mapped[UUID | None]
    status: Mapped[str]
    sent_at: Mapped[datetime | None] = mapped_column(When)
    ready_at: Mapped[datetime | None] = mapped_column(When)
    reason: Mapped[str] = mapped_column(default="")
    document_id: Mapped[UUID | None]


class Reservation(TenantMixin, Base):
    __tablename__ = "reservations"
    branch_id: Mapped[UUID]
    table_id: Mapped[UUID]
    name: Mapped[str]
    phone: Mapped[str]
    covers: Mapped[int]
    at: Mapped[datetime] = mapped_column(When)
    ends_at: Mapped[datetime] = mapped_column(When)
    status: Mapped[str]
