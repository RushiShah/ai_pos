from decimal import Decimal
from uuid import UUID

from sqlalchemy import Numeric
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, TenantMixin

Money = Numeric(19, 4)


class Payment(TenantMixin, Base):
    """Money received: for a sale, an order deposit, a gift card or a customer top-up. Never rewritten."""
    __tablename__ = "payments"
    branch_id: Mapped[UUID]
    register_id: Mapped[UUID | None]
    received_by: Mapped[UUID]
    method: Mapped[str]
    amount: Mapped[Decimal] = mapped_column(Money)
    fee: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    reference: Mapped[str] = mapped_column(default="")
    sale_id: Mapped[UUID | None]
    document_id: Mapped[UUID | None]
    account_id: Mapped[UUID | None]  # the gift card or customer topped up
    shift_id: Mapped[UUID | None]  # the drawer it went into


class Refund(TenantMixin, Base):
    """Money given back. Never rewritten."""
    __tablename__ = "refunds"
    branch_id: Mapped[UUID]
    register_id: Mapped[UUID | None]
    shift_id: Mapped[UUID | None]
    made_by: Mapped[UUID]
    method: Mapped[str]
    amount: Mapped[Decimal] = mapped_column(Money)
    reference: Mapped[str] = mapped_column(default="")
    return_id: Mapped[UUID | None]
    document_id: Mapped[UUID | None]  # a deposit given back
    sale_id: Mapped[UUID | None]  # the sale it was paid on


class Authorisation(TenantMixin, Base):
    """A payment that must be confirmed before a sale completes."""
    __tablename__ = "authorisations"
    device_id: Mapped[UUID]
    method: Mapped[str]
    amount: Mapped[Decimal] = mapped_column(Money)
    status: Mapped[str]
    account_id: Mapped[UUID | None]
    sale_id: Mapped[UUID | None]


class GiftCard(TenantMixin, Base):
    __tablename__ = "gift_cards"
    code: Mapped[str]


class ValueEntry(TenantMixin, Base):
    """Money held for a gift card or customer. The balance is the sum."""
    __tablename__ = "value_entries"
    account_id: Mapped[UUID]
    amount: Mapped[Decimal] = mapped_column(Money)
    source_id: Mapped[UUID]  # the payment or authorisation that caused it
