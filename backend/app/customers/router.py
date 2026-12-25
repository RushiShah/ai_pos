from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.access import service as access
from app.audit import service as audit
from app.auth.deps import CurrentCtx, Db
from app.auth.schemas import Name
from app.core.errors import AppError, not_found
from app.core.model import now
from app.customers.models import Customer
from app.org.router import serialise
from app.payments import service as payments

router = APIRouter(tags=["customers"])


class CustomerIn(BaseModel):
    name: Name
    phone: str | None = Field(None, max_length=50)
    email: str | None = Field(None, max_length=200)
    tax_number: str | None = Field(None, max_length=100)
    address: str | None = Field(None, max_length=500)
    price_group: str | None = Field(None, max_length=200)
    tax_exempt: bool = False


class CustomerPatch(CustomerIn):
    name: Name | None = None
    tax_exempt: bool | None = None


def require(db: Session, ctx, action: str) -> None:
    """Customers belong to the whole business, so holding the permission at any branch is enough."""
    if access.allowed_ids(db, ctx, f"customers.{action}", "branch") == set():
        raise AppError(403, "forbidden", "You do not have permission to do this")


def by_phone(db: Session, phone: str) -> Customer | None:
    return db.scalar(select(Customer).where(Customer.phone == phone, Customer.archived_at.is_(None)))


def _check_phone(db: Session, phone: str | None, keep: UUID | None = None) -> None:
    other = by_phone(db, phone) if phone else None
    if other and other.id != keep:
        raise AppError(409, "phone_taken", f"{other.name} already has that phone number")


def _get(db: Session, id: UUID) -> Customer:
    row = db.get(Customer, id)
    if row is None:
        raise not_found()
    return row


@router.get("/customers")
def customers(ctx: CurrentCtx, db: Db, search: str = ""):
    require(db, ctx, "view")
    query = select(Customer).where(Customer.archived_at.is_(None))
    if search:
        query = query.where(or_(Customer.name.icontains(search, autoescape=True),
                                Customer.phone.icontains(search, autoescape=True)))
    return [serialise(c) | {"credit": payments.money(db, ctx.tenant_id, payments.value_of(db, c.id))}
            for c in db.scalars(query.order_by(Customer.name).limit(500))]


@router.post("/customers", status_code=201)
def create(data: CustomerIn, ctx: CurrentCtx, db: Db):
    require(db, ctx, "create")
    _check_phone(db, data.phone)
    row = Customer(tenant_id=ctx.tenant_id, **data.model_dump())
    db.add(row)
    db.flush()
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action="customer.create", entity_type="customer",
                 entity_id=row.id, after={"name": row.name}, ip=ctx.ip)
    return serialise(row)


@router.patch("/customers/{id}")
def update(id: UUID, data: CustomerPatch, ctx: CurrentCtx, db: Db):
    require(db, ctx, "edit")
    row = _get(db, id)
    changes = {k: v for k, v in data.model_dump(exclude_unset=True).items()
               if v is not None or k not in ("name", "tax_exempt")}
    _check_phone(db, changes.get("phone"), row.id)
    for key, value in changes.items():
        setattr(row, key, value)
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action="customer.edit", entity_type="customer",
                 entity_id=row.id, after=changes, ip=ctx.ip)
    return serialise(row)


@router.post("/customers/{id}/archive")
def archive(id: UUID, ctx: CurrentCtx, db: Db):
    require(db, ctx, "edit")
    row = _get(db, id)
    row.archived_at = now()
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action="customer.archive", entity_type="customer",
                 entity_id=row.id, ip=ctx.ip)
    return {"ok": True}
