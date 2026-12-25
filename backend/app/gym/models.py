from datetime import date, datetime
from uuid import UUID

from sqlalchemy import DateTime
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, TenantMixin


class MembershipPlan(TenantMixin, Base):
    __tablename__ = "membership_plans"
    name: Mapped[str]
    product_id: Mapped[UUID]  # what is billed each period
    period_days: Mapped[int]
    grace_days: Mapped[int]


class Membership(TenantMixin, Base):
    __tablename__ = "memberships"
    customer_id: Mapped[UUID]
    plan_id: Mapped[UUID]
    branch_id: Mapped[UUID]
    code: Mapped[str]
    cancelled_reason: Mapped[str | None]
    auto_renew: Mapped[bool]
    reminded_for: Mapped[date | None]  # the period end already warned about


class Period(TenantMixin, Base):
    __tablename__ = "membership_periods"
    membership_id: Mapped[UUID]
    starts: Mapped[date]
    ends: Mapped[date]
    document_id: Mapped[UUID]


class Checkin(TenantMixin, Base):
    __tablename__ = "checkins"
    membership_id: Mapped[UUID]
    branch_id: Mapped[UUID]
    allowed: Mapped[bool]
    reason: Mapped[str]


class ClassSession(TenantMixin, Base):
    __tablename__ = "class_sessions"
    branch_id: Mapped[UUID]
    name: Mapped[str]
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    minutes: Mapped[int]
    capacity: Mapped[int]
    trainer_id: Mapped[UUID | None]


class ClassBooking(TenantMixin, Base):
    __tablename__ = "class_bookings"
    session_id: Mapped[UUID]
    membership_id: Mapped[UUID]
    status: Mapped[str]
