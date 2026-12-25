from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import DateTime
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, TenantMixin
from app.payments.models import Money


class Shift(TenantMixin, Base):
    """One cashier's drawer from opening float to count."""
    __tablename__ = "shifts"
    branch_id: Mapped[UUID]
    register_id: Mapped[UUID]
    opened_by: Mapped[UUID]
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    opening_float: Mapped[Decimal] = mapped_column(Money)
    closed_by: Mapped[UUID | None]
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    counted: Mapped[Decimal | None] = mapped_column(Money)
    expected_at_close: Mapped[Decimal | None] = mapped_column(Money)
    note: Mapped[str] = mapped_column(default="")
    approved_by: Mapped[UUID | None]
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CashMovement(TenantMixin, Base):
    """Cash put in or taken out other than by a sale, or the drawer opened. Never rewritten."""
    __tablename__ = "cash_movements"
    shift_id: Mapped[UUID]
    kind: Mapped[str]
    amount: Mapped[Decimal] = mapped_column(Money)
    reason: Mapped[str]
    made_by: Mapped[UUID]
    made_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
