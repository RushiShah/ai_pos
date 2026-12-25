from uuid import UUID

from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, TenantMixin
from app.org.models import Archivable


class RegisterDevice(TenantMixin, Archivable, Base):
    __tablename__ = "register_devices"
    register_id: Mapped[UUID]
    kind: Mapped[str]
    name: Mapped[str]
    station_id: Mapped[UUID | None]  # which kitchen station a kitchen printer serves
    simulate: Mapped[str] = mapped_column(default="ok")
    status: Mapped[str] = mapped_column(default="not_tested")
    last_error: Mapped[str] = mapped_column(default="")


class DeviceJob(TenantMixin, Base):
    __tablename__ = "device_jobs"
    device_id: Mapped[UUID]
    content: Mapped[str]
    status: Mapped[str]
    error: Mapped[str] = mapped_column(default="")
    attempts: Mapped[int] = mapped_column(default=0)
