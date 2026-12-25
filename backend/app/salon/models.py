from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import ARRAY, DateTime, Numeric, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, TenantMixin

When = DateTime(timezone=True)


class ServiceProfile(TenantMixin, Base):
    __tablename__ = "service_profiles"
    product_id: Mapped[UUID]
    duration_minutes: Mapped[int]
    staff_ids: Mapped[list[UUID]] = mapped_column(ARRAY(Uuid))  # who may perform it; empty means anyone
    deposit: Mapped[Decimal] = mapped_column(Numeric(19, 4))


class Resource(TenantMixin, Base):
    __tablename__ = "salon_resources"
    branch_id: Mapped[UUID]
    name: Mapped[str]


class Appointment(TenantMixin, Base):
    __tablename__ = "appointments"
    branch_id: Mapped[UUID]
    customer_id: Mapped[UUID]
    product_id: Mapped[UUID]
    staff_id: Mapped[UUID]
    resource_id: Mapped[UUID | None]
    starts_at: Mapped[datetime] = mapped_column(When)
    ends_at: Mapped[datetime] = mapped_column(When)
    status: Mapped[str]
    series_id: Mapped[UUID | None]
    document_id: Mapped[UUID | None]
    package_id: Mapped[UUID | None]  # the package plan this visit used
    notes: Mapped[str]
    reminded_at: Mapped[datetime | None] = mapped_column(When)


class PackagePlan(TenantMixin, Base):
    __tablename__ = "package_plans"
    product_id: Mapped[UUID]
    service_id: Mapped[UUID]
    sessions: Mapped[int]
    valid_days: Mapped[int]
