from datetime import date
from decimal import Decimal

from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, TenantMixin


class Subscription(TenantMixin, Base):
    __tablename__ = "subscriptions"
    plan: Mapped[str]
    cycle: Mapped[str]
    status: Mapped[str]  # "trialing" or "active"; anything later follows from the dates
    period_start: Mapped[date]
    period_end: Mapped[date]
    cancel: Mapped[bool]
    payment_reference: Mapped[str]


class Invoice(TenantMixin, Base):
    __tablename__ = "subscription_invoices"
    number: Mapped[str]
    plan: Mapped[str]
    cycle: Mapped[str]
    amount: Mapped[Decimal]
    currency: Mapped[str]
    status: Mapped[str]
    period_start: Mapped[date]
    period_end: Mapped[date]


class PlanOverride(Base):
    __tablename__ = "plan_overrides"
    key: Mapped[str] = mapped_column(primary_key=True)
    data: Mapped[dict] = mapped_column(JSONB)
