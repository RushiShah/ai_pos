from sqlalchemy.orm import Mapped

from app.core.model import Base, TenantMixin


class ModuleActivation(TenantMixin, Base):
    __tablename__ = "module_activations"
    module_key: Mapped[str]
    active: Mapped[bool]
