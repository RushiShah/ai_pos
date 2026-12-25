"""What the module routers share."""
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.access import service as access
from app.audit import service as audit
from app.core.context import Ctx
from app.core.errors import AppError, not_found
from app.customers import service as customers
from app.customers.models import Customer
from app.org.models import Branch


def branch(db: Session, ctx: Ctx, branch_id: UUID, permission: str) -> Branch:
    access.require(db, ctx, permission, access.Scope("branch", branch_id))
    row = db.get(Branch, branch_id)
    if row is None:
        raise not_found()
    return row


def customer(db: Session, id: UUID) -> Customer:
    found = customers.resolve(db, id)
    if found is None:
        raise not_found()
    return found


def conflict(message: str) -> AppError:
    return AppError(409, "conflict", message)


def invalid(message: str) -> AppError:
    return AppError(422, "validation_error", message)


def lock(db: Session, key: str) -> None:
    db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(key, 0))))


def record(db: Session, ctx: Ctx, action: str, entity: str, id: UUID, **after) -> None:
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action=action, entity_type=entity, entity_id=id,
                 after=after, ip=ctx.ip)
