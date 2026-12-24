from datetime import date
from uuid import UUID

from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, TenantMixin


class TaxCategory(TenantMixin, Base):
    __tablename__ = "tax_categories"
    name: Mapped[str]


class TaxRateSet(TenantMixin, Base):
    __tablename__ = "tax_rate_sets"
    category_id: Mapped[UUID]
    effective_from: Mapped[date]
    components: Mapped[list] = mapped_column(JSONB)
