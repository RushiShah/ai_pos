from decimal import Decimal
from uuid import UUID

from sqlalchemy import Numeric
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, TenantMixin


class Promotion(TenantMixin, Base):
    __tablename__ = "promotions"
    name: Mapped[str]
    code: Mapped[str | None]
    active: Mapped[bool] = mapped_column(default=True)
    usage_limit: Mapped[int | None]
    per_customer_limit: Mapped[int | None]
    rules: Mapped[dict] = mapped_column(JSONB)  # what the engine reads


class PromotionUse(TenantMixin, Base):
    """One sale that took an offer, for limits and campaign reporting."""
    __tablename__ = "promotion_uses"
    promotion_id: Mapped[UUID]
    sale_id: Mapped[UUID]
    customer_id: Mapped[UUID | None]
    amount: Mapped[Decimal] = mapped_column(Numeric(19, 4))
