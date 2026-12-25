from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import Numeric
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, TenantMixin


class RoomType(TenantMixin, Base):
    __tablename__ = "room_types"
    name: Mapped[str]
    product_id: Mapped[UUID]  # what a night is sold as; its price and tax apply
    sleeps: Mapped[int]


class Room(TenantMixin, Base):
    __tablename__ = "rooms"
    branch_id: Mapped[UUID]
    room_type_id: Mapped[UUID]
    number: Mapped[str]
    housekeeping: Mapped[str]  # clean, dirty, out_of_service


class Stay(TenantMixin, Base):
    __tablename__ = "stays"
    branch_id: Mapped[UUID]
    number: Mapped[str]
    room_type_id: Mapped[UUID]
    room_id: Mapped[UUID | None]
    customer_id: Mapped[UUID]
    arrives: Mapped[date]
    departs: Mapped[date]
    adults: Mapped[int]
    rate: Mapped[Decimal] = mapped_column(Numeric(19, 4))  # per night, as agreed when booked
    status: Mapped[str]  # booked, in_house, checked_out, cancelled, no_show
    document_id: Mapped[UUID | None]


class FolioCharge(TenantMixin, Base):
    __tablename__ = "folio_charges"
    stay_id: Mapped[UUID]
    product_id: Mapped[UUID]
    name: Mapped[str]
    quantity: Mapped[Decimal] = mapped_column(Numeric(19, 4))
    unit_price: Mapped[Decimal] = mapped_column(Numeric(19, 4))
    added_by: Mapped[UUID]
    void_reason: Mapped[str]
