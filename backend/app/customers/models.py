from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import DateTime, Numeric
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, TenantMixin


class Customer(TenantMixin, Base):
    __tablename__ = "customers"
    name: Mapped[str]
    phone: Mapped[str | None]
    email: Mapped[str | None]
    tax_number: Mapped[str | None]
    address: Mapped[str | None]
    addresses: Mapped[list] = mapped_column(JSONB, default=list)
    price_group: Mapped[str | None]
    tax_exempt: Mapped[bool] = mapped_column(default=False)
    region: Mapped[str] = mapped_column(default="")
    reverse_charge: Mapped[bool] = mapped_column(default=False)
    language: Mapped[str] = mapped_column(default="")
    birthday: Mapped[date | None]
    marketing_email: Mapped[bool] = mapped_column(default=False)
    marketing_sms: Mapped[bool] = mapped_column(default=False)
    credit_limit: Mapped[Decimal | None] = mapped_column(Numeric(19, 4))
    referred_by: Mapped[UUID | None]
    merged_into: Mapped[UUID | None]  # a duplicate points at the record that survived it
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CustomerNote(TenantMixin, Base):
    __tablename__ = "customer_notes"
    customer_id: Mapped[UUID]
    kind: Mapped[str]
    text: Mapped[str]
    rating: Mapped[int | None]
    author_id: Mapped[UUID]


class PointEntry(TenantMixin, Base):
    """Loyalty points in and out. A balance is the sum."""
    __tablename__ = "point_entries"
    customer_id: Mapped[UUID]
    points: Mapped[Decimal] = mapped_column(Numeric(19, 4))
    reason: Mapped[str]
    source_id: Mapped[UUID]
    sale_id: Mapped[UUID | None]


class Campaign(TenantMixin, Base):
    __tablename__ = "campaigns"
    name: Mapped[str]
    channel: Mapped[str]
    message: Mapped[str]
    segment: Mapped[dict] = mapped_column(JSONB)
    recipients: Mapped[int]
    sent_by: Mapped[UUID]
