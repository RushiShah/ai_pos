from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import DateTime, Numeric
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, TenantMixin

AT = DateTime(timezone=True)


class Employee(TenantMixin, Base):
    __tablename__ = "employees"
    user_id: Mapped[UUID]
    job_title: Mapped[str] = mapped_column(default="")
    status: Mapped[str] = mapped_column(default="active")
    pay_reference: Mapped[str] = mapped_column(default="")
    hourly_rate: Mapped[Decimal | None] = mapped_column(Numeric(19, 4))
    hired_on: Mapped[date | None]


class AttendanceEvent(TenantMixin, Base):
    __tablename__ = "attendance_events"
    user_id: Mapped[UUID]
    branch_id: Mapped[UUID]
    kind: Mapped[str]
    at: Mapped[datetime] = mapped_column(AT)
    source: Mapped[str]


class AttendanceCorrection(TenantMixin, Base):
    """A manager's figure for a day. The events stay as they were."""
    __tablename__ = "attendance_corrections"
    user_id: Mapped[UUID]
    branch_id: Mapped[UUID]
    day: Mapped[date]
    worked_minutes: Mapped[int]
    reason: Mapped[str]
    corrected_by: Mapped[UUID]


class RotaEntry(TenantMixin, Base):
    __tablename__ = "rota_entries"
    user_id: Mapped[UUID]
    branch_id: Mapped[UUID]
    day: Mapped[date]
    starts: Mapped[str]
    ends: Mapped[str]
    note: Mapped[str] = mapped_column(default="")


class CommissionRule(TenantMixin, Base):
    __tablename__ = "commission_rules"
    name: Mapped[str]
    percent: Mapped[Decimal] = mapped_column(Numeric(7, 4))
    product_id: Mapped[UUID | None]
    category_id: Mapped[UUID | None]
    user_id: Mapped[UUID | None]
    active: Mapped[bool] = mapped_column(default=True)
    monthly_target: Mapped[Decimal | None] = mapped_column(Numeric(19, 4))  # pays only on sales above this


class CommissionEntry(TenantMixin, Base):
    """Commission as earned when the sale happened; later rule changes do not rewrite it."""
    __tablename__ = "commission_entries"
    user_id: Mapped[UUID]
    sale_id: Mapped[UUID]
    amount: Mapped[Decimal] = mapped_column(Numeric(19, 4))
    base: Mapped[Decimal] = mapped_column(Numeric(19, 4))  # the sale value credited to this person
    reason: Mapped[str]
    source_id: Mapped[UUID]
    at: Mapped[datetime] = mapped_column(AT)


class Tip(TenantMixin, Base):
    __tablename__ = "tips"
    user_id: Mapped[UUID]
    branch_id: Mapped[UUID]
    sale_id: Mapped[UUID | None]
    amount: Mapped[Decimal] = mapped_column(Numeric(19, 4))
    method: Mapped[str]
    recorded_by: Mapped[UUID]
    at: Mapped[datetime] = mapped_column(AT)
