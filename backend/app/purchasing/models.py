from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import DateTime, Numeric
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, TenantMixin

Money = Numeric(19, 4)


class Supplier(TenantMixin, Base):
    __tablename__ = "suppliers"
    name: Mapped[str]
    contact: Mapped[str]
    email: Mapped[str]
    phone: Mapped[str]
    address: Mapped[str]
    tax_number: Mapped[str]
    terms_days: Mapped[int]
    payment_details: Mapped[str]
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SupplierProduct(TenantMixin, Base):
    __tablename__ = "supplier_products"
    supplier_id: Mapped[UUID]
    product_id: Mapped[UUID]
    sku: Mapped[str]
    price: Mapped[Decimal] = mapped_column(Money)
    lead_days: Mapped[int]


class PurchaseOrder(TenantMixin, Base):
    __tablename__ = "purchase_orders"
    number: Mapped[str]
    supplier_id: Mapped[UUID]
    warehouse_id: Mapped[UUID]
    status: Mapped[str]  # requested, approved, part_received, received, cancelled
    expected_on: Mapped[date | None]
    note: Mapped[str]
    lines: Mapped[list] = mapped_column(JSONB)
    created_by: Mapped[UUID]
    approved_by: Mapped[UUID | None]
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class GoodsReceipt(TenantMixin, Base):
    __tablename__ = "goods_receipts"
    number: Mapped[str]
    supplier_id: Mapped[UUID]
    order_id: Mapped[UUID | None]
    warehouse_id: Mapped[UUID]
    lines: Mapped[list] = mapped_column(JSONB)
    note: Mapped[str]
    received_by: Mapped[UUID]


class SupplierInvoice(TenantMixin, Base):
    __tablename__ = "supplier_invoices"
    supplier_id: Mapped[UUID]
    order_id: Mapped[UUID | None]
    number: Mapped[str]
    invoice_date: Mapped[date]
    due_date: Mapped[date]
    lines: Mapped[list] = mapped_column(JSONB)
    total: Mapped[Decimal] = mapped_column(Money)
    status: Mapped[str]  # matched, mismatch, unmatched, approved
    differences: Mapped[list] = mapped_column(JSONB)
    approved_by: Mapped[UUID | None]


class SupplierPayment(TenantMixin, Base):
    __tablename__ = "supplier_payments"
    supplier_id: Mapped[UUID]
    amount: Mapped[Decimal] = mapped_column(Money)
    method: Mapped[str]
    reference: Mapped[str]
    paid_on: Mapped[date]
    made_by: Mapped[UUID]
    account_id: Mapped[UUID | None]


class PurchaseReturn(TenantMixin, Base):
    __tablename__ = "purchase_returns"
    number: Mapped[str]
    supplier_id: Mapped[UUID]
    warehouse_id: Mapped[UUID]
    lines: Mapped[list] = mapped_column(JSONB)
    total: Mapped[Decimal] = mapped_column(Money)
    reason: Mapped[str]
    made_by: Mapped[UUID]
