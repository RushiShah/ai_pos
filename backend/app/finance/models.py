from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import Numeric
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, TenantMixin

Money = Numeric(19, 4)


class ExpenseCategory(TenantMixin, Base):
    __tablename__ = "expense_categories"
    name: Mapped[str]
    account: Mapped[str]  # the ledger account it exports to


class MoneyAccount(TenantMixin, Base):
    __tablename__ = "money_accounts"
    name: Mapped[str]
    kind: Mapped[str]
    opening_balance: Mapped[Decimal] = mapped_column(Money)


class Expense(TenantMixin, Base):
    """Never rewritten: a mistake is undone by a second, negative row."""
    __tablename__ = "expenses"
    branch_id: Mapped[UUID]
    category_id: Mapped[UUID]
    amount: Mapped[Decimal] = mapped_column(Money)  # including tax
    tax_amount: Mapped[Decimal] = mapped_column(Money)
    supplier: Mapped[str]
    note: Mapped[str]
    spent_on: Mapped[date]
    account_id: Mapped[UUID | None]  # paid from here; empty while still owed
    attachment_name: Mapped[str | None]
    attachment_type: Mapped[str | None]
    reverses: Mapped[UUID | None]
    made_by: Mapped[UUID]


class AccountTransfer(TenantMixin, Base):
    """Money moved between accounts; one end is empty for a deposit or withdrawal."""
    __tablename__ = "account_transfers"
    from_id: Mapped[UUID | None]
    to_id: Mapped[UUID | None]
    amount: Mapped[Decimal] = mapped_column(Money)
    moved_on: Mapped[date]
    note: Mapped[str]
    made_by: Mapped[UUID]


class Settlement(TenantMixin, Base):
    """What a payment provider or the bank actually paid, against what was taken."""
    __tablename__ = "settlements"
    method: Mapped[str]
    starts: Mapped[date]
    ends: Mapped[date]
    expected: Mapped[Decimal] = mapped_column(Money)
    received: Mapped[Decimal] = mapped_column(Money)
    account_id: Mapped[UUID]
    settled_on: Mapped[date]
    made_by: Mapped[UUID]


class PeriodClose(TenantMixin, Base):
    __tablename__ = "period_closes"
    through: Mapped[date]
    closed_by: Mapped[UUID]
