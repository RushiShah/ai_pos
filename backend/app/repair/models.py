from datetime import date
from uuid import UUID

from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, TenantMixin


class RepairJob(TenantMixin, Base):
    __tablename__ = "repair_jobs"
    number: Mapped[str]
    branch_id: Mapped[UUID]
    customer_id: Mapped[UUID]
    device: Mapped[str]
    serial: Mapped[str]
    problem: Mapped[str]
    diagnosis: Mapped[str]
    status: Mapped[str]
    technician_id: Mapped[UUID | None]
    lines: Mapped[list] = mapped_column(JSONB)  # parts and labour: the estimate
    warranty_days: Mapped[int]
    warranty_until: Mapped[date | None]
    under_warranty: Mapped[bool]
    document_id: Mapped[UUID | None]


class RepairEvent(TenantMixin, Base):
    __tablename__ = "repair_events"
    job_id: Mapped[UUID]
    status: Mapped[str]
    note: Mapped[str]
    user_id: Mapped[UUID]
