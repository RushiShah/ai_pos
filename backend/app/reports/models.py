from datetime import date
from uuid import UUID

from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, TenantMixin


class ReportView(TenantMixin, Base):
    __tablename__ = "report_views"
    user_id: Mapped[UUID]
    report: Mapped[str]
    name: Mapped[str]
    params: Mapped[dict] = mapped_column(JSONB)
    shared: Mapped[bool]


class ReportSchedule(TenantMixin, Base):
    __tablename__ = "report_schedules"
    user_id: Mapped[UUID]
    report: Mapped[str]
    name: Mapped[str]
    params: Mapped[dict] = mapped_column(JSONB)
    frequency: Mapped[str]
    email: Mapped[str]
    next_on: Mapped[date]
