from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, TenantMixin


class Archivable:
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LegalEntity(TenantMixin, Archivable, Base):
    __tablename__ = "legal_entities"
    name: Mapped[str]
    trading_name: Mapped[str | None]
    contact: Mapped[dict] = mapped_column(JSONB, default=dict)
    tax_registrations: Mapped[list] = mapped_column(JSONB, default=list)


class Branch(TenantMixin, Archivable, Base):
    __tablename__ = "branches"
    legal_entity_id: Mapped[UUID]
    name: Mapped[str]
    code: Mapped[str]
    address: Mapped[dict] = mapped_column(JSONB, default=dict)
    timezone: Mapped[str]
    business_hours: Mapped[dict] = mapped_column(JSONB, default=dict)
    holidays: Mapped[list] = mapped_column(JSONB, default=list)


class Warehouse(TenantMixin, Archivable, Base):
    __tablename__ = "warehouses"
    branch_id: Mapped[UUID]
    name: Mapped[str]
    purpose: Mapped[str] = mapped_column(default="sellable")  # or "quarantine": never sold from


class Register(TenantMixin, Archivable, Base):
    __tablename__ = "registers"
    branch_id: Mapped[UUID]
    name: Mapped[str]
    code: Mapped[str]


class Device(TenantMixin, Archivable, Base):
    __tablename__ = "devices"
    register_id: Mapped[UUID]
    name: Mapped[str]
    device_code: Mapped[str]
    number: Mapped[int | None]
    token_hash: Mapped[str | None]
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
