from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import ARRAY, DateTime, Numeric, Text, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, TenantMixin

Money = Numeric(19, 4)


class Category(TenantMixin, Base):
    __tablename__ = "categories"
    name: Mapped[str]
    parent_id: Mapped[UUID | None]


class Brand(TenantMixin, Base):
    __tablename__ = "brands"
    name: Mapped[str]


class Unit(TenantMixin, Base):
    __tablename__ = "units"
    name: Mapped[str]
    code: Mapped[str]
    base_unit_id: Mapped[UUID | None]
    factor: Mapped[Decimal | None] = mapped_column(Numeric(12, 3))


class Product(TenantMixin, Base):
    __tablename__ = "products"
    name: Mapped[str]
    description: Mapped[str] = mapped_column(default="")
    type: Mapped[str]
    sku: Mapped[str | None]
    internal_ref: Mapped[str | None]
    category_id: Mapped[UUID | None]
    brand_id: Mapped[UUID | None]
    unit_id: Mapped[UUID | None]
    tax_category_id: Mapped[UUID | None]
    parent_id: Mapped[UUID | None]
    tags: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    attributes: Mapped[dict] = mapped_column(JSONB, default=dict)
    price: Mapped[Decimal] = mapped_column(Money)
    cost: Mapped[Decimal | None] = mapped_column(Money)
    min_price: Mapped[Decimal | None] = mapped_column(Money)
    max_price: Mapped[Decimal | None] = mapped_column(Money)
    quick_key: Mapped[bool] = mapped_column(default=False)
    returnable: Mapped[bool] = mapped_column(default=True)
    tracking: Mapped[str] = mapped_column(default="none")  # batch or serial
    track_stock: Mapped[bool]
    unavailable_branch_ids: Mapped[list[UUID]] = mapped_column(ARRAY(Uuid), default=list)
    consignment_supplier_id: Mapped[UUID | None]
    image_type: Mapped[str | None]
    image_bytes: Mapped[int] = mapped_column(default=0)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Barcode(TenantMixin, Base):
    __tablename__ = "barcodes"
    product_id: Mapped[UUID]
    code: Mapped[str]


class ProductAttachment(TenantMixin, Base):
    __tablename__ = "product_attachments"
    product_id: Mapped[UUID]
    name: Mapped[str]
    content_type: Mapped[str]
    size: Mapped[int]


class BundleComponent(TenantMixin, Base):
    __tablename__ = "bundle_components"
    bundle_id: Mapped[UUID]
    product_id: Mapped[UUID]
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    group_name: Mapped[str | None]


class PriceList(TenantMixin, Base):
    __tablename__ = "price_lists"
    name: Mapped[str]
    branch_id: Mapped[UUID | None]
    customer_group: Mapped[str | None]
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PriceEntry(TenantMixin, Base):
    __tablename__ = "price_entries"
    list_id: Mapped[UUID]
    product_id: Mapped[UUID]
    min_quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    price: Mapped[Decimal] = mapped_column(Money)
