from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, IdMixin


class Tenant(IdMixin, Base):
    __tablename__ = "tenants"

    name: Mapped[str]
    status: Mapped[str] = mapped_column(default="active")
    country: Mapped[str]
    currency: Mapped[str]
    locale: Mapped[str]
    timezone: Mapped[str]
    business_type: Mapped[str]
    plan: Mapped[str] = mapped_column(default="trial")
    profile: Mapped[dict] = mapped_column(JSONB, default=dict)
    branding: Mapped[dict] = mapped_column(JSONB, default=dict)
