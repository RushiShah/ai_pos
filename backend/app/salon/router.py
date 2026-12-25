"""Appointments, resources and prepaid packages."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.notify import service as notify
from app.access import service as access
from app.auth.deps import CurrentCtx, Db
from app.auth.schemas import Name
from app.catalog import pricing
from app.catalog.models import Product
from app.core.context import Ctx
from app.core.errors import not_found
from app.core.ids import new_id
from app.core.model import now
from app.core.types import Money
from app.customers.models import Customer
from app.modules import billing, common
from app.modules.router import requires_module
from app.payments import service as payments
from app.org.models import Branch
from app.returns.models import Return, ReturnLine
from app.sales.models import Sale, SaleLine, SalesDocument
from app.salon.models import Appointment, PackagePlan, Resource, ServiceProfile
from app.settings_ import registry as settings_registry, service as settings
from app.tenants.models import Tenant
from app.users.models import User

settings_registry.define("salon.cancel_hours", int, 24, ["tenant"])

router = APIRouter(prefix="/salon", tags=["salon"], dependencies=[requires_module("salon")])


class ProfileIn(BaseModel):
    duration_minutes: int = Field(ge=5, le=1440)
    staff_ids: list[UUID] = Field([], max_length=100)
    deposit: Money = Decimal(0)


class ResourceIn(BaseModel):
    branch_id: UUID
    name: Name


class AppointmentIn(BaseModel):
    branch_id: UUID
    customer_id: UUID
    product_id: UUID
    staff_id: UUID
    resource_id: UUID | None = None
    starts_at: AwareDatetime
    notes: str = Field("", max_length=500)
    repeat_weeks: int = Field(0, ge=0, le=12)
    times: int = Field(1, ge=1, le=26)


class Reschedule(BaseModel):
    starts_at: AwareDatetime
    staff_id: UUID | None = None


class Status(BaseModel):
    status: Literal["arrived", "completed", "cancelled", "no_show"]
    use_package: bool = False


class PackageIn(BaseModel):
    product_id: UUID
    service_id: UUID
    sessions: int = Field(ge=1, le=500)
    valid_days: int = Field(ge=1, le=3650)


@router.get("/services")
def services(ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "products.view")
    profiles = {p.product_id: p for p in db.scalars(select(ServiceProfile))}
    return [{"product_id": p.id, "name": p.name, "price": payments.money(db, ctx.tenant_id, p.price),
             "duration_minutes": profiles[p.id].duration_minutes, "staff_ids": profiles[p.id].staff_ids,
             "deposit": payments.money(db, ctx.tenant_id, profiles[p.id].deposit)}
            for p in db.scalars(select(Product).where(Product.id.in_(profiles), Product.archived_at.is_(None))
                                .order_by(Product.name))]


@router.put("/services/{product_id}")
def set_service(product_id: UUID, data: ProfileIn, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "settings.edit")
    product = db.get(Product, product_id)
    if product is None:
        raise not_found()
    if any(db.get(User, id) is None for id in data.staff_ids):
        raise not_found()
    if data.deposit > product.price:
        raise common.invalid("The deposit is more than the price")
    row = db.scalar(select(ServiceProfile).where(ServiceProfile.product_id == product_id))
    if row is None:
        row = ServiceProfile(tenant_id=ctx.tenant_id, product_id=product_id)
        db.add(row)
    for key, value in data.model_dump().items():
        setattr(row, key, value)
    db.flush()
    common.record(db, ctx, "service.set", "service_profile", row.id, **data.model_dump(mode="json"))
    return {"ok": True}


@router.get("/resources")
def resources(ctx: CurrentCtx, db: Db, branch_id: UUID):
    common.branch(db, ctx, branch_id, "sales.view")
    return [{"id": r.id, "name": r.name} for r in db.scalars(
        select(Resource).where(Resource.branch_id == branch_id).order_by(Resource.name))]


@router.post("/resources", status_code=201)
def add_resource(data: ResourceIn, ctx: CurrentCtx, db: Db):
    common.branch(db, ctx, data.branch_id, "settings.edit")
    row = Resource(tenant_id=ctx.tenant_id, **data.model_dump())
    db.add(row)
    db.flush()
    common.record(db, ctx, "resource.create", "salon_resource", row.id, name=row.name)
    return {"id": row.id, "name": row.name}


def _show(db: Session, a: Appointment) -> dict:
    document = a.document_id and db.get(SalesDocument, a.document_id)
    profile = db.scalar(select(ServiceProfile).where(ServiceProfile.product_id == a.product_id))
    state = billing.state(db, a.document_id)
    return {"id": a.id, "branch_id": a.branch_id, "customer_id": a.customer_id,
            "customer": db.get(Customer, a.customer_id).name, "product_id": a.product_id,
            "service": db.get(Product, a.product_id).name, "staff_id": a.staff_id,
            "staff": db.get(User, a.staff_id).name, "resource_id": a.resource_id, "starts_at": a.starts_at,
            "ends_at": a.ends_at, "status": a.status, "notes": a.notes, "series_id": a.series_id,
            "payment": state, "used_package": a.package_id is not None,
            "bill": billing.summary(db, document) if state == "billed" else None,
            "deposit_due": payments.money(db, a.tenant_id, profile.deposit) if profile else None}


def _free(db: Session, tenant_id: UUID, staff_id: UUID, resource_id: UUID | None, start: datetime,
          end: datetime, but: UUID | None = None) -> None:
    common.lock(db, f"diary:{tenant_id}")
    who = [Appointment.staff_id == staff_id]
    if resource_id:
        who.append(Appointment.resource_id == resource_id)
    clash = db.scalar(select(Appointment).where(
        or_(*who), Appointment.status.in_(("booked", "arrived")), Appointment.starts_at < end,
        Appointment.ends_at > start, Appointment.id != (but or new_id())).limit(1))
    if clash:
        what = "That person" if clash.staff_id == staff_id else "That room or chair"
        raise common.conflict(f"{what} is already booked at {clash.starts_at:%Y-%m-%d %H:%M} UTC")


def _performer(db: Session, profile: ServiceProfile, staff_id: UUID) -> None:
    user = db.get(User, staff_id)
    if user is None or user.status != "active":
        raise not_found()
    if profile.staff_ids and staff_id not in profile.staff_ids:
        raise common.invalid(f"{user.name} does not perform this service")


def _bill(db: Session, ctx: Ctx, a: Appointment):
    product = db.get(Product, a.product_id)
    price = pricing.price_for(db, product, branch_id=a.branch_id)
    document = billing.raise_bill(db, ctx.tenant_id, ctx.user_id, a.branch_id, [(product, Decimal(1), price)],
                                  customer_id=a.customer_id, salesperson_id=a.staff_id,
                                  note=f"Appointment {a.starts_at:%Y-%m-%d %H:%M}")
    a.document_id = document.id
    return document


@router.post("/appointments", status_code=201)
def book(data: AppointmentIn, ctx: CurrentCtx, db: Db):
    common.branch(db, ctx, data.branch_id, "sales.create")
    buyer = common.customer(db, data.customer_id)
    profile = db.scalar(select(ServiceProfile).where(ServiceProfile.product_id == data.product_id))
    if profile is None:
        raise common.invalid("Set up how long this service takes first")
    _performer(db, profile, data.staff_id)
    if data.resource_id:
        resource = db.get(Resource, data.resource_id)
        if resource is None or resource.branch_id != data.branch_id:
            raise not_found()
    if data.times > 1 and not data.repeat_weeks:
        raise common.invalid("Choose how often it repeats")
    series = new_id() if data.times > 1 else None
    made = []
    for n in range(data.times):
        start = data.starts_at + timedelta(weeks=data.repeat_weeks * n)
        end = start + timedelta(minutes=profile.duration_minutes)
        _free(db, ctx.tenant_id, data.staff_id, data.resource_id, start, end)
        row = Appointment(tenant_id=ctx.tenant_id, branch_id=data.branch_id, customer_id=buyer.id,
                          product_id=data.product_id, staff_id=data.staff_id, resource_id=data.resource_id,
                          starts_at=start, ends_at=end, status="booked", series_id=series, notes=data.notes)
        db.add(row)
        db.flush()
        if profile.deposit and n == 0:  # the deposit is taken on the bill at the till
            _bill(db, ctx, row)
        common.record(db, ctx, "appointment.book", "appointment", row.id, starts_at=start.isoformat())
        made.append(row)
    db.flush()
    return [_show(db, a) for a in made]


@router.get("/appointments")
def appointments(ctx: CurrentCtx, db: Db, branch_id: UUID, start: date, end: date):
    zone = common.branch(db, ctx, branch_id, "sales.view").timezone
    day = func.date(func.timezone(zone, Appointment.starts_at))
    rows = db.scalars(select(Appointment).where(Appointment.branch_id == branch_id, day >= start, day <= end)
                      .order_by(Appointment.starts_at).limit(1000))
    return [_show(db, a) for a in rows]


def _get(db: Session, ctx: Ctx, id: UUID) -> Appointment:
    row = db.get(Appointment, id, with_for_update=True)
    if row is None:
        raise not_found()
    common.branch(db, ctx, row.branch_id, "sales.create")
    if row.status not in ("booked", "arrived"):
        raise common.conflict(f"This appointment is already {row.status.replace('_', ' ')}")
    return row


@router.post("/appointments/{id}/reschedule")
def reschedule(id: UUID, data: Reschedule, ctx: CurrentCtx, db: Db):
    row = _get(db, ctx, id)
    staff_id = data.staff_id or row.staff_id
    profile = db.scalar(select(ServiceProfile).where(ServiceProfile.product_id == row.product_id))
    _performer(db, profile, staff_id)
    end = data.starts_at + (row.ends_at - row.starts_at)
    _free(db, ctx.tenant_id, staff_id, row.resource_id, data.starts_at, end, but=row.id)
    row.starts_at, row.ends_at, row.staff_id, row.reminded_at = data.starts_at, end, staff_id, None
    db.flush()
    common.record(db, ctx, "appointment.reschedule", "appointment", id, starts_at=data.starts_at.isoformat())
    return _show(db, row)


def packages_of(db: Session, customer_id: UUID) -> list[dict]:
    """What this customer bought, less what was returned and used. Nothing is kept twice."""
    out = []
    for plan in db.scalars(select(PackagePlan)):
        since = now() - timedelta(days=plan.valid_days)
        sales = select(Sale.id).where(Sale.customer_id == customer_id, Sale.sold_at >= since)
        bought = db.scalar(select(func.coalesce(func.sum(SaleLine.quantity), 0)).where(
            SaleLine.sale_id.in_(sales), SaleLine.product_id == plan.product_id))
        back = db.scalar(select(func.coalesce(func.sum(ReturnLine.quantity), 0))
                         .join(Return, Return.id == ReturnLine.return_id)
                         .where(Return.sale_id.in_(sales), ReturnLine.product_id == plan.product_id))
        total = int(bought - back) * plan.sessions
        if total <= 0:
            continue
        used = db.scalar(select(func.count()).select_from(Appointment).where(
            Appointment.customer_id == customer_id, Appointment.package_id == plan.id,
            Appointment.starts_at >= since))
        out.append({"plan_id": plan.id, "service_id": plan.service_id, "name": db.get(Product, plan.product_id).name,
                    "sessions": total, "used": used, "left": max(total - used, 0)})
    return out


def _settle_missed(db: Session, ctx: Ctx, a: Appointment, late: bool) -> None:
    """A deposit already taken becomes the fee for a late cancellation or no-show."""
    document = a.document_id and db.get(SalesDocument, a.document_id, with_for_update=True)
    if not document or document.status != "open":
        return
    deposit = payments.paid(db, document_id=document.id)
    if not deposit:
        document.status = "cancelled"
    elif late:
        fee = billing.service_product(db, ctx.tenant_id, "No-show fee", "FEE-NOSHOW")
        document.lines = [{"product_id": str(fee.id), "name": fee.name, "quantity": "1",
                           "unit_price": f"{deposit:.4f}", "choices": []}]
        document.total = deposit


@router.post("/appointments/{id}/status")
def set_status(id: UUID, data: Status, ctx: CurrentCtx, db: Db):
    row = _get(db, ctx, id)
    if data.status == "completed":
        if data.use_package:
            common.lock(db, f"package:{row.customer_id}")
            plan = next((p for p in packages_of(db, row.customer_id)
                         if p["service_id"] == row.product_id and p["left"]), None)
            if plan is None:
                raise common.conflict("There is no session left in a package for this service")
            row.package_id = plan["plan_id"]
            _settle_missed(db, ctx, row, late=False)
        elif not billing.state(db, row.document_id):
            _bill(db, ctx, row)
    elif data.status in ("cancelled", "no_show"):
        notice = timedelta(hours=settings.get(db, "salon.cancel_hours"))
        _settle_missed(db, ctx, row, late=data.status == "no_show" or row.starts_at - now() < notice)
    row.status = data.status
    db.flush()
    common.record(db, ctx, f"appointment.{data.status}", "appointment", id)
    return _show(db, row)


@router.get("/customers/{customer_id}/history")
def history(customer_id: UUID, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "customers.view")
    common.customer(db, customer_id)
    rows = db.scalars(select(Appointment).where(Appointment.customer_id == customer_id)
                      .order_by(Appointment.starts_at.desc()).limit(200))
    return [_show(db, a) for a in rows]


@router.get("/packages")
def packages(ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "products.view")
    return [{"id": p.id, "product_id": p.product_id, "name": db.get(Product, p.product_id).name,
             "service_id": p.service_id, "service": db.get(Product, p.service_id).name, "sessions": p.sessions,
             "valid_days": p.valid_days} for p in db.scalars(select(PackagePlan))]


@router.post("/packages", status_code=201)
def add_package(data: PackageIn, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "settings.edit")
    if db.get(Product, data.product_id) is None or db.get(Product, data.service_id) is None:
        raise not_found()
    if db.scalar(select(PackagePlan.id).where(PackagePlan.product_id == data.product_id)):
        raise common.conflict("That product already is a package")
    row = PackagePlan(tenant_id=ctx.tenant_id, **data.model_dump())
    db.add(row)
    db.flush()
    common.record(db, ctx, "package.create", "package_plan", row.id, sessions=row.sessions)
    return {"id": row.id}


@router.get("/customers/{customer_id}/packages")
def customer_packages(customer_id: UUID, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "customers.view")
    return packages_of(db, common.customer(db, customer_id).id)


def remind(db: Session, tenant_id: UUID) -> int:
    """Text everyone expected in the next day who has not been told."""
    sent = 0
    for a in db.scalars(select(Appointment).where(
            Appointment.status == "booked", Appointment.reminded_at.is_(None), Appointment.starts_at > now(),
            Appointment.starts_at <= now() + timedelta(hours=24)).with_for_update()):
        phone = db.get(Customer, a.customer_id).phone
        if phone:
            local = a.starts_at.astimezone(ZoneInfo(db.get(Branch, a.branch_id).timezone))
            notify.customer(db, tenant_id, "appointment.reminder", phone=phone, business=db.get(Tenant, tenant_id).name,
                            service=db.get(Product, a.product_id).name, when=f"{local:%d %b at %H:%M}")
            a.reminded_at = now()
            sent += 1
    return sent
