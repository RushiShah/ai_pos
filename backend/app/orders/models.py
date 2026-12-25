from decimal import Decimal
from uuid import UUID

from sqlalchemy import Numeric
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, TenantMixin


class Channel(TenantMixin, Base):
    __tablename__ = "sales_channels"
    name: Mapped[str]
    kind: Mapped[str]  # online, marketplace or phone
    price_group: Mapped[str | None]  # a price list for this group prices the channel
    active: Mapped[bool] = mapped_column(default=True)


class Order(TenantMixin, Base):
    __tablename__ = "online_orders"
    number: Mapped[str]
    channel_id: Mapped[UUID]
    branch_id: Mapped[UUID]
    external_id: Mapped[str | None]
    body_hash: Mapped[str]
    fulfilment: Mapped[str]  # collect, ship or delivery
    status: Mapped[str]
    customer_id: Mapped[UUID | None]
    address: Mapped[str]
    carrier: Mapped[str] = mapped_column(default="")
    tracking: Mapped[str] = mapped_column(default="")
    lines: Mapped[list] = mapped_column(JSONB)
    total: Mapped[Decimal] = mapped_column(Numeric(19, 4))
    document_id: Mapped[UUID | None]  # holds the stock and, unpaid, is collected at a till
    sale_id: Mapped[UUID | None]
    short: Mapped[bool]  # no branch had everything
    test: Mapped[bool]
    refunded: Mapped[bool] = mapped_column(default=False)
