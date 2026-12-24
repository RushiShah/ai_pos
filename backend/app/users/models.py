from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, TenantMixin


class User(TenantMixin, Base):
    __tablename__ = "users"

    email: Mapped[str]
    name: Mapped[str]
    status: Mapped[str] = mapped_column(default="active")
