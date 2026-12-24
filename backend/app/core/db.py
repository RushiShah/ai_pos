from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session

from app.core.config import settings

engine = create_engine(settings.database_url, pool_pre_ping=True)


class Base(DeclarativeBase):
    pass


def set_tenant(db: Session, tenant_id: UUID) -> None:
    """Scope the current transaction to one tenant (row-level security)."""
    db.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant_id)})


@contextmanager
def session_scope(tenant_id: UUID | None = None) -> Iterator[Session]:
    with Session(engine, expire_on_commit=False) as db:
        if tenant_id:
            set_tenant(db, tenant_id)
        yield db
        db.commit()
