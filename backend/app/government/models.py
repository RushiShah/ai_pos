from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, TenantMixin


class Filing(TenantMixin, Base):
    """What was sent to a tax authority and what came back. Never rewritten."""
    __tablename__ = "government_filings"
    kind: Mapped[str]
    subject: Mapped[str]  # the sale, or the period
    reference: Mapped[str]
    status: Mapped[str]
    request: Mapped[dict] = mapped_column(JSONB)
    response: Mapped[dict] = mapped_column(JSONB)
