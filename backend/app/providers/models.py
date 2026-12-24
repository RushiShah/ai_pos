from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import Base, IdMixin


class MockMessage(IdMixin, Base):
    __tablename__ = "mock_messages"
    channel: Mapped[str]
    recipient: Mapped[str]
    subject: Mapped[str | None]
    body: Mapped[str]
