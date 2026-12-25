from datetime import date, timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.access import service as access
from app.audit import service as audit
from app.auth.deps import CurrentCtx, Db
from app.auth.schemas import Name
from app.core.db import session_scope
from app.core.errors import AppError, not_found
from app.core.ids import new_id
from app.core.model import now
from app.core.types import Money
from app.customers import service
from app.customers.models import Campaign, Customer, CustomerNote
from app.org.router import serialise
from app.payments import service as payments
from app.payments.router import till_guard
from app.pos import devices
from app.providers import registry as providers
from app.sales.models import Sale, SaleLine

router = APIRouter(tags=["customers"])

NOT_NULL = ("name", "tax_exempt", "region", "language", "reverse_charge", "addresses", "marketing_email", "marketing_sms")


class Address(BaseModel):
    label: str = Field("", max_length=50)
    text: str = Field(min_length=1, max_length=500)


class CustomerIn(BaseModel):
    name: Name
    phone: str | None = Field(None, max_length=50)
    email: str | None = Field(None, max_length=200)
    tax_number: str | None = Field(None, max_length=100)
    address: str | None = Field(None, max_length=500)
    addresses: list[Address] = Field([], max_length=10)
    price_group: str | None = Field(None, max_length=200)
    tax_exempt: bool = False
    region: str = Field("", max_length=20)
    reverse_charge: bool = False
    language: Literal["", "en", "es", "fr", "hi", "ar"] = ""  # for messages to them
    birthday: date | None = None
    marketing_email: bool = False
    marketing_sms: bool = False
    credit_limit: Money | None = None
    referred_by: UUID | None = None


class CustomerPatch(CustomerIn):
    name: Name | None = None
    tax_exempt: bool | None = None
    region: str | None = Field(None, max_length=20)
    language: Literal["", "en", "es", "fr", "hi", "ar"] | None = None
    reverse_charge: bool | None = None
    addresses: list[Address] | None = Field(None, max_length=10)
    marketing_email: bool | None = None
    marketing_sms: bool | None = None


class NoteIn(BaseModel):
    kind: Literal["note", "feedback", "support"] = "note"
    text: str = Field(min_length=1, max_length=2000)
    rating: int | None = Field(None, ge=1, le=5)


class Merge(BaseModel):
    from_id: UUID


class Redeem(BaseModel):
    id: UUID
    points: Annotated[int, Field(gt=0, le=10**9)]


class TillRedeem(Redeem):
    cashier_id: UUID


class Segment(BaseModel):
    group: str | None = Field(None, max_length=200)
    birthday_month: int | None = Field(None, ge=1, le=12)
    inactive_days: int | None = Field(None, ge=1, le=3650)


class CampaignIn(BaseModel):
    name: Name
    channel: Literal["email", "sms"]
    message: str = Field(min_length=1, max_length=1000)
    segment: Segment = Segment()


def require(db: Session, ctx, permission: str) -> None:
    """Customers belong to the whole business, so holding the permission at any branch is enough."""
    if "." not in permission:
        permission = f"customers.{permission}"
    if access.allowed_ids(db, ctx, permission, "branch") == set():
        raise AppError(403, "forbidden", "You do not have permission to do this")


def by_phone(db: Session, phone: str) -> Customer | None:
    return db.scalar(select(Customer).where(Customer.phone == phone, Customer.archived_at.is_(None)))


def _check_phone(db: Session, phone: str | None, keep: UUID | None = None) -> None:
    other = by_phone(db, phone) if phone else None
    if other and other.id != keep:
        raise AppError(409, "phone_taken", f"{other.name} already has that phone number")


def _check_referrer(db: Session, referrer: UUID | None, own: UUID | None = None) -> None:
    if referrer and (referrer == own or db.get(Customer, referrer) is None):
        raise AppError(422, "validation_error", "Choose another customer as the referrer")


def _get(db: Session, id: UUID) -> Customer:
    row = db.get(Customer, id)
    if row is None:
        raise not_found()
    return row


def _describe(db: Session, c: Customer, owed=None) -> dict:
    money = lambda value: payments.money(db, c.tenant_id, value)  # noqa: E731
    return serialise(c) | {
        "credit": money(payments.value_of(db, c.id)), "points": service.plain(service.points(db, c.id)),
        "owed": money(service.owed(db, c.id) if owed is None else owed),
        "credit_limit": None if c.credit_limit is None else money(c.credit_limit)}


@router.get("/customers")
def customers(ctx: CurrentCtx, db: Db, search: str = ""):
    require(db, ctx, "view")
    query = select(Customer).where(Customer.archived_at.is_(None))
    if search:
        query = query.where(or_(Customer.name.icontains(search, autoescape=True),
                                Customer.phone.icontains(search, autoescape=True),
                                Customer.email.icontains(search, autoescape=True)))
    owed = service.owed_by_customer(db)
    return [_describe(db, c, owed.get(c.id, 0)) for c in db.scalars(query.order_by(Customer.name).limit(500))]


def _keys(c: Customer):
    digits = "".join(filter(str.isdigit, c.phone or ""))
    if len(digits) >= 6:
        yield "phone", digits
    if c.email:
        yield "email", c.email.strip().lower()
    yield "name", " ".join(c.name.lower().split())


@router.get("/customers/duplicates")
def duplicates(ctx: CurrentCtx, db: Db):
    require(db, ctx, "edit")
    group_of: dict = {}  # key -> group
    groups: list[list[Customer]] = []
    for c in db.scalars(select(Customer).where(Customer.archived_at.is_(None)).order_by(Customer.created_at)):
        keys = list(_keys(c))
        found = []
        for key in keys:
            group = group_of.get(key)
            if group is not None and all(group is not f for f in found):
                found.append(group)
        if found:
            group = found[0]
            for extra in found[1:]:  # two groups turn out to be one
                group.extend(extra)
                extra.clear()
                group_of.update({k: group for k, v in group_of.items() if v is extra})
        else:
            group = []
            groups.append(group)
        group.append(c)
        group_of.update({key: group for key in keys})
    return [[{"id": c.id, "name": c.name, "phone": c.phone, "email": c.email} for c in g]
            for g in groups if len(g) > 1][:100]


@router.post("/customers", status_code=201)
def create(data: CustomerIn, ctx: CurrentCtx, db: Db):
    require(db, ctx, "create")
    _check_phone(db, data.phone)
    _check_referrer(db, data.referred_by)
    row = Customer(tenant_id=ctx.tenant_id, **data.model_dump())
    db.add(row)
    db.flush()
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action="customer.create", entity_type="customer",
                 entity_id=row.id, after={"name": row.name}, ip=ctx.ip)
    return serialise(row)


@router.get("/customers/{id}")
def one(id: UUID, ctx: CurrentCtx, db: Db):
    require(db, ctx, "view")
    c = _get(db, id)
    ids = service.family(db, c.id)
    money = lambda value: payments.money(db, ctx.tenant_id, value)  # noqa: E731
    sales = db.scalars(select(Sale).where(Sale.customer_id.in_(ids)).order_by(Sale.sold_at.desc()).limit(100)).all()
    favourites = db.execute(
        select(SaleLine.name, func.sum(SaleLine.quantity)).join(Sale, Sale.id == SaleLine.sale_id)
        .where(Sale.customer_id.in_(ids)).group_by(SaleLine.name)
        .order_by(func.sum(SaleLine.quantity).desc()).limit(5)).all()
    reached = service.tier(db, c.id)
    notes = db.scalars(select(CustomerNote).where(CustomerNote.customer_id.in_(ids))
                       .order_by(CustomerNote.created_at.desc()))
    return _describe(db, c) | {
        "tier": reached and reached["name"], "spent": money(service.spent(db, c.id)),
        "visits": db.scalar(select(func.count(Sale.id)).where(Sale.customer_id.in_(ids))),
        "sales": [{"id": s.id, "number": s.number, "sold_at": s.sold_at, "total": money(s.total)} for s in sales],
        "favourites": [{"name": name, "quantity": service.plain(quantity)} for name, quantity in favourites],
        "notes": [{"id": n.id, "kind": n.kind, "text": n.text, "rating": n.rating, "at": n.created_at}
                  for n in notes]}


@router.patch("/customers/{id}")
def update(id: UUID, data: CustomerPatch, ctx: CurrentCtx, db: Db):
    require(db, ctx, "edit")
    row = _get(db, id)
    changes = {k: v for k, v in data.model_dump(exclude_unset=True).items() if v is not None or k not in NOT_NULL}
    _check_phone(db, changes.get("phone"), row.id)
    _check_referrer(db, changes.get("referred_by"), row.id)
    for key, value in changes.items():
        setattr(row, key, value)
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action="customer.edit", entity_type="customer",
                 entity_id=row.id, after=changes, ip=ctx.ip)
    return serialise(row)


@router.post("/customers/{id}/notes", status_code=201)
def add_note(id: UUID, data: NoteIn, ctx: CurrentCtx, db: Db):
    require(db, ctx, "edit")
    _get(db, id)
    db.add(CustomerNote(tenant_id=ctx.tenant_id, customer_id=id, author_id=ctx.user_id, **data.model_dump()))
    return {"ok": True}


@router.post("/customers/{id}/merge")
def merge(id: UUID, data: Merge, ctx: CurrentCtx, db: Db):
    require(db, ctx, "edit")
    for key in sorted([id, data.from_id], key=str):
        payments.lock(db, key)
    keep, gone = _get(db, id), _get(db, data.from_id)
    if keep.id == gone.id or keep.archived_at or gone.archived_at:
        raise AppError(422, "validation_error", "Choose two different, current customers")
    credit, points = payments.value_of(db, gone.id), service.points(db, gone.id)
    move = new_id()
    if credit:
        payments.add_value(db, ctx.tenant_id, gone.id, -credit, move)
        payments.add_value(db, ctx.tenant_id, keep.id, credit, move)
    service.add_points(db, ctx.tenant_id, gone.id, -points, "merge", move)
    gone.merged_into, gone.archived_at = keep.id, now()
    db.flush()
    service.add_points(db, ctx.tenant_id, keep.id, points, "merge", move)
    for field in ("phone", "email", "tax_number", "address", "price_group", "birthday", "credit_limit"):
        if getattr(keep, field) is None:
            setattr(keep, field, getattr(gone, field))
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action="customer.merge", entity_type="customer",
                 entity_id=keep.id, after={"merged": gone.id, "name": gone.name}, ip=ctx.ip)
    return {"ok": True}


@router.post("/customers/{id}/archive")
def archive(id: UUID, ctx: CurrentCtx, db: Db):
    require(db, ctx, "edit")
    row = _get(db, id)
    row.archived_at = now()
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action="customer.archive", entity_type="customer",
                 entity_id=row.id, ip=ctx.ip)
    return {"ok": True}


def _redeem(db, tenant_id, id: UUID, data: Redeem, actor_id) -> dict:
    customer = service.resolve(db, id)
    if customer is None:
        raise not_found()
    service.redeem(db, tenant_id, customer.id, data.id, data.points)
    audit.record(db, tenant_id=tenant_id, actor_id=actor_id, action="customer.redeem", entity_type="customer",
                 entity_id=customer.id, after={"points": data.points})
    return {"points": service.plain(service.points(db, customer.id)),
            "credit": payments.money(db, tenant_id, payments.value_of(db, customer.id))}


@router.post("/customers/{id}/redeem")
def redeem(id: UUID, data: Redeem, ctx: CurrentCtx, db: Db):
    require(db, ctx, "edit")
    return _redeem(db, ctx.tenant_id, id, data, ctx.user_id)


@router.post("/pos/customers/{id}/redeem")
def till_redeem(id: UUID, data: TillRedeem, till: devices.Till = Depends(devices.identify)):
    with session_scope(till.tenant_id) as db:
        till_guard(db, till, data.cashier_id)
        return _redeem(db, till.tenant_id, id, data, data.cashier_id)


def _audience(db: Session, data: CampaignIn) -> list[str]:
    consent, address = ((Customer.marketing_email, Customer.email) if data.channel == "email"
                        else (Customer.marketing_sms, Customer.phone))
    query = select(Customer).where(Customer.archived_at.is_(None), consent.is_(True), address.is_not(None))
    segment = data.segment
    if segment.group:
        query = query.where(Customer.price_group == segment.group)
    if segment.birthday_month:
        query = query.where(func.extract("month", Customer.birthday) == segment.birthday_month)
    if segment.inactive_days:
        since = now() - timedelta(days=segment.inactive_days)
        query = query.where(~select(Sale.id).where(Sale.customer_id == Customer.id, Sale.sold_at >= since).exists())
    return [getattr(c, address.key) for c in db.scalars(query)]


@router.get("/campaigns")
def campaigns(ctx: CurrentCtx, db: Db):
    require(db, ctx, "promotions.view")
    return [serialise(c) for c in db.scalars(select(Campaign).order_by(Campaign.created_at.desc()).limit(200))]


@router.post("/campaigns/preview")
def preview(data: CampaignIn, ctx: CurrentCtx, db: Db):
    require(db, ctx, "promotions.create")
    return {"recipients": len(_audience(db, data))}


@router.post("/campaigns", status_code=201)
def send(data: CampaignIn, ctx: CurrentCtx, db: Db):
    require(db, ctx, "promotions.create")
    audience = _audience(db, data)
    if len(audience) > 2000:
        raise AppError(422, "too_many", "Send to at most 2000 people at a time; narrow the audience")
    for to in audience:
        if data.channel == "email":
            providers.email().send(to, data.name, data.message)
        else:
            providers.sms().send(to, data.message)
    row = Campaign(tenant_id=ctx.tenant_id, name=data.name, channel=data.channel, message=data.message,
                   segment=data.segment.model_dump(exclude_none=True), recipients=len(audience), sent_by=ctx.user_id)
    db.add(row)
    db.flush()
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action="campaign.send", entity_type="campaign",
                 entity_id=row.id, after={"name": row.name, "recipients": row.recipients}, ip=ctx.ip)
    return serialise(row)
