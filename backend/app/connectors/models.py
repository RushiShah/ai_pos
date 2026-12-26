from uuid import UUID

from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, TenantMixin


class Connection(TenantMixin, Base):
    __tablename__ = "connections"
    kind: Mapped[str]
    name: Mapped[str]
    channel_id: Mapped[UUID | None]  # where orders from a delivery app or store are filed
    config: Mapped[dict] = mapped_column(JSONB)
    behaves: Mapped[str]  # how the simulated service answers: ok or down
    last_error: Mapped[str]


class ConnectionRun(TenantMixin, Base):
    """One thing sent to or fetched from a service, and what came of it."""
    __tablename__ = "connection_runs"
    connection_id: Mapped[UUID]
    action: Mapped[str]
    status: Mapped[str]  # done or failed
    summary: Mapped[str]
    error: Mapped[str]
    params: Mapped[dict] = mapped_column(JSONB)  # enough to try again
    detail: Mapped[dict] = mapped_column(JSONB)
    retried: Mapped[bool]
