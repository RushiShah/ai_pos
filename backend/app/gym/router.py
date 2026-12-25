"""Membership plans, renewals, the door, and classes. Recurring fees are billed, not charged to a card."""
import secrets
from datetime import date, datetime, timedelta
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter
from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.notify import service as notify
from app.access import service as access
from app.auth.deps import CurrentCtx, Db
from app.auth.schemas import Name
from app.catalog.models import Product
from app.core.context import Ctx
from app.core.errors import not_found
from app.core.model import now
from app.core.types import Money
from app.customers.models import Customer
from app.gym.models import Checkin, ClassBooking, ClassSession, Membership, MembershipPlan, Period
from app.modules import billing, common
from app.modules.router import requires_module
from app.org.models import Branch
from app.payments import service as payments
from app.sales.models import SalesDocument

router = APIRouter(prefix="/gym", tags=["memberships"], dependencies=[requires_module("gym")])

REFUSED = {"cancelled": "The membership was cancelled", "unpaid": "The fee is not paid",
           "expired": "The membership has ended", "frozen": "The membership is frozen"}


class PlanIn(BaseModel):
    name: Name
    price: Money
    period_days: int = Field(ge=1, le=3650)
    grace_days: int = Field(0, ge=0, le=60)


class MemberIn(BaseModel):
    customer_id: UUID
    plan_id: UUID
    branch_id: UUID
    auto_renew: bool = False


class Freeze(BaseModel):
    days: int = Field(ge=1, le=365)


class Reason(BaseModel):
    reason: Name


class CheckinIn(BaseModel):
    branch_id: UUID
    code: str = Field(min_length=3, max_length=50)  # member code or phone number


class ClassIn(BaseModel):
    branch_id: UUID
    name: Name
    starts_at: AwareDatetime
    minutes: int = Field(ge=5, le=600)
    capacity: int = Field(ge=1, le=1000)
    trainer_id: UUID | None = None


class BookIn(BaseModel):
    membership_id: UUID


def _today(db: Session, branch_id: UUID) -> date:
    return now().astimezone(ZoneInfo(db.get(Branch, branch_id).timezone)).date()


def _periods(db: Session, membership_id: UUID) -> list[Period]:
    """Those still standing: a cancelled bill takes its period with it."""
    return [p for p in db.scalars(select(Period).where(Period.membership_id == membership_id).order_by(Period.starts))
            if billing.state(db, p.document_id)]


def state(db: Session, m: Membership, today: date, periods: list[Period] | None = None) -> str:
    if m.cancelled_reason is not None:
        return "cancelled"
    periods = _periods(db, m.id) if periods is None else periods
    paid = [p for p in periods if billing.state(db, p.document_id) == "paid"]
    if any(p.starts <= today <= p.ends for p in paid):
        return "active"
    if any(p.starts > today for p in paid):
        return "frozen"
    grace = db.get(MembershipPlan, m.plan_id).grace_days
    if any(p.ends < today <= p.ends + timedelta(days=grace) for p in paid):
        return "active"
    return "unpaid" if any(billing.state(db, p.document_id) == "billed" and p.ends >= today for p in periods) \
        else "expired"


def _show(db: Session, m: Membership, detail: bool = False) -> dict:
    periods = _periods(db, m.id)
    plan = db.get(MembershipPlan, m.plan_id)
    customer = db.get(Customer, m.customer_id)
    waiting = next((p for p in periods if billing.state(db, p.document_id) == "billed"), None)
    out = {"id": m.id, "code": m.code, "customer_id": m.customer_id, "name": customer.name, "phone": customer.phone,
           "plan": plan.name, "plan_id": plan.id, "branch_id": m.branch_id, "auto_renew": m.auto_renew,
           "state": state(db, m, _today(db, m.branch_id), periods),
           "ends": periods[-1].ends.isoformat() if periods else None,
           "bill": billing.summary(db, db.get(SalesDocument, waiting.document_id)) if waiting else None}
    if detail:
        out["periods"] = [{"starts": p.starts, "ends": p.ends, "payment": billing.state(db, p.document_id)}
                          for p in periods]
        out["checkins"] = [{"at": c.created_at, "allowed": c.allowed, "reason": c.reason} for c in db.scalars(
            select(Checkin).where(Checkin.membership_id == m.id).order_by(Checkin.created_at.desc()).limit(100))]
    return out


@router.get("/plans")
def plans(ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "products.view")
    return [{"id": p.id, "name": p.name, "price": payments.money(db, ctx.tenant_id, db.get(Product, p.product_id).price),
             "period_days": p.period_days, "grace_days": p.grace_days, "product_id": p.product_id}
            for p in db.scalars(select(MembershipPlan).order_by(MembershipPlan.name))]


@router.post("/plans", status_code=201)
def add_plan(data: PlanIn, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "settings.edit")
    product = Product(tenant_id=ctx.tenant_id, name=f"Membership: {data.name}", type="service", price=data.price,
                      track_stock=False, returnable=False)
    db.add(product)
    db.flush()
    row = MembershipPlan(tenant_id=ctx.tenant_id, product_id=product.id,
                         **data.model_dump(exclude={"price"}))
    db.add(row)
    db.flush()
    common.record(db, ctx, "membership_plan.create", "membership_plan", row.id, name=row.name, price=str(data.price))
    return {"id": row.id, "name": row.name}


def _bill_period(db: Session, tenant_id: UUID, actor_id: UUID, m: Membership, starts: date) -> Period:
    plan = db.get(MembershipPlan, m.plan_id)
    product = db.get(Product, plan.product_id)
    ends = starts + timedelta(days=plan.period_days - 1)
    document = billing.raise_bill(db, tenant_id, actor_id, m.branch_id, [(product, Decimal(1), product.price)],
                                  customer_id=m.customer_id, note=f"{plan.name} {starts} to {ends}")
    row = Period(tenant_id=tenant_id, membership_id=m.id, starts=starts, ends=ends, document_id=document.id)
    db.add(row)
    db.flush()
    return row


@router.post("/memberships", status_code=201)
def join(data: MemberIn, ctx: CurrentCtx, db: Db):
    common.branch(db, ctx, data.branch_id, "sales.create")
    buyer = common.customer(db, data.customer_id)
    if db.get(MembershipPlan, data.plan_id) is None:
        raise not_found()
    common.lock(db, f"membership:{buyer.id}")
    today = _today(db, data.branch_id)
    for other in db.scalars(select(Membership).where(Membership.customer_id == buyer.id,
                                                     Membership.plan_id == data.plan_id)):
        if state(db, other, today) not in ("cancelled", "expired"):
            raise common.conflict(f"{buyer.name} already has this membership")
    row = Membership(tenant_id=ctx.tenant_id, customer_id=buyer.id, plan_id=data.plan_id, branch_id=data.branch_id,
                     code=f"M{secrets.randbelow(10**8):08d}", auto_renew=data.auto_renew)
    db.add(row)
    db.flush()
    _bill_period(db, ctx.tenant_id, ctx.user_id, row, today)
    common.record(db, ctx, "membership.create", "membership", row.id, code=row.code)
    return _show(db, row)


@router.get("/memberships")
def members(ctx: CurrentCtx, db: Db, branch_id: UUID):
    common.branch(db, ctx, branch_id, "sales.view")
    return [_show(db, m) for m in db.scalars(select(Membership).where(Membership.branch_id == branch_id)
                                             .order_by(Membership.created_at.desc()).limit(500))]


def _get(db: Session, ctx: Ctx, id: UUID, permission: str = "sales.create") -> Membership:
    row = db.get(Membership, id, with_for_update=True)
    if row is None:
        raise not_found()
    common.branch(db, ctx, row.branch_id, permission)
    return row


@router.get("/memberships/{id}")
def one(id: UUID, ctx: CurrentCtx, db: Db):
    return _show(db, _get(db, ctx, id, "sales.view"), detail=True)


@router.post("/memberships/{id}/renew")
def renew(id: UUID, ctx: CurrentCtx, db: Db):
    row = _get(db, ctx, id)
    if row.cancelled_reason is not None:
        raise common.conflict("The membership was cancelled")
    periods = _periods(db, id)
    if any(billing.state(db, p.document_id) == "billed" for p in periods):
        raise common.conflict("A fee is already waiting to be paid")
    today = _today(db, row.branch_id)
    _bill_period(db, ctx.tenant_id, ctx.user_id, row,
                 max(today, periods[-1].ends + timedelta(days=1)) if periods else today)
    common.record(db, ctx, "membership.renew", "membership", id)
    return _show(db, row)


@router.post("/memberships/{id}/freeze")
def freeze(id: UUID, data: Freeze, ctx: CurrentCtx, db: Db):
    """The unused time moves later by the days asked for."""
    row = _get(db, ctx, id)
    today = _today(db, row.branch_id)
    if state(db, row, today) != "active":
        raise common.conflict("Only an active membership can be frozen")
    for period in _periods(db, id):
        if period.starts > today:
            period.starts += timedelta(days=data.days)
        if period.ends >= today:
            period.ends += timedelta(days=data.days)
    db.flush()
    common.record(db, ctx, "membership.freeze", "membership", id, days=data.days)
    return _show(db, row)


@router.post("/memberships/{id}/cancel")
def cancel(id: UUID, data: Reason, ctx: CurrentCtx, db: Db):
    row = _get(db, ctx, id)
    if row.cancelled_reason is not None:
        raise common.conflict("Already cancelled")
    for period in _periods(db, id):
        document = db.get(SalesDocument, period.document_id, with_for_update=True)
        if document.status == "open" and not payments.paid(db, document_id=document.id):
            document.status = "cancelled"
    row.cancelled_reason = data.reason
    db.flush()
    common.record(db, ctx, "membership.cancel", "membership", id, reason=data.reason)
    return _show(db, row)


@router.post("/checkin")
def checkin(data: CheckinIn, ctx: CurrentCtx, db: Db):
    common.branch(db, ctx, data.branch_id, "sales.create")
    code = data.code.strip()
    found = db.scalars(select(Membership).join(Customer, Customer.id == Membership.customer_id)
                       .where((Membership.code == code.upper()) | (Customer.phone == code))
                       .order_by(Membership.created_at.desc())).all()
    if not found:
        raise not_found()
    today = _today(db, data.branch_id)
    states = [(state(db, m, today), m) for m in found]
    held, membership = next(((s, m) for s, m in states if s == "active"), states[0])
    allowed = held == "active"
    reason = "" if allowed else REFUSED[held]
    db.add(Checkin(tenant_id=ctx.tenant_id, membership_id=membership.id, branch_id=data.branch_id, allowed=allowed,
                   reason=reason))
    # a real door controller would be told here
    return {"allowed": allowed, "reason": reason, "name": db.get(Customer, membership.customer_id).name,
            "door": "simulated"}


def _session(db: Session, s: ClassSession) -> dict:
    bookings = db.execute(select(ClassBooking, Customer.name, Membership.code)
                          .join(Membership, Membership.id == ClassBooking.membership_id)
                          .join(Customer, Customer.id == Membership.customer_id)
                          .where(ClassBooking.session_id == s.id, ClassBooking.status != "cancelled")
                          .order_by(ClassBooking.created_at)).all()
    return {"id": s.id, "name": s.name, "starts_at": s.starts_at, "minutes": s.minutes, "capacity": s.capacity,
            "booked": len(bookings),
            "bookings": [{"id": b.id, "name": name, "code": code, "status": b.status} for b, name, code in bookings]}


@router.get("/classes")
def classes(ctx: CurrentCtx, db: Db, branch_id: UUID):
    common.branch(db, ctx, branch_id, "sales.view")
    return [_session(db, s) for s in db.scalars(select(ClassSession).where(
        ClassSession.branch_id == branch_id, ClassSession.starts_at >= now() - timedelta(days=1))
        .order_by(ClassSession.starts_at).limit(200))]


@router.post("/classes", status_code=201)
def add_class(data: ClassIn, ctx: CurrentCtx, db: Db):
    common.branch(db, ctx, data.branch_id, "sales.create")
    row = ClassSession(tenant_id=ctx.tenant_id, **data.model_dump())
    db.add(row)
    db.flush()
    common.record(db, ctx, "class.create", "class_session", row.id, name=row.name)
    return _session(db, row)


@router.post("/classes/{id}/book", status_code=201)
def book_class(id: UUID, data: BookIn, ctx: CurrentCtx, db: Db):
    common.lock(db, f"class:{id}")
    session = db.get(ClassSession, id)
    if session is None:
        raise not_found()
    common.branch(db, ctx, session.branch_id, "sales.create")
    member = db.get(Membership, data.membership_id)
    if member is None:
        raise not_found()
    held = state(db, member, _today(db, session.branch_id))
    if held != "active":
        raise common.conflict(REFUSED[held])
    live = select(func.count()).select_from(ClassBooking).where(ClassBooking.session_id == id,
                                                                ClassBooking.status != "cancelled")
    if db.scalar(live.where(ClassBooking.membership_id == member.id)):
        raise common.conflict("Already booked on this class")
    if db.scalar(live) >= session.capacity:
        raise common.conflict("The class is full")
    row = ClassBooking(tenant_id=ctx.tenant_id, session_id=id, membership_id=member.id, status="booked")
    db.add(row)
    db.flush()
    return {"id": row.id}


@router.post("/bookings/{id}/{outcome}")
def booking(id: UUID, outcome: str, ctx: CurrentCtx, db: Db):
    row = db.get(ClassBooking, id, with_for_update=True)
    if row is None or outcome not in ("attended", "cancelled"):
        raise not_found()
    common.branch(db, ctx, db.get(ClassSession, row.session_id).branch_id, "sales.create")
    row.status = outcome
    return {"ok": True}


def remind(db: Session, tenant_id: UUID, today: date) -> int:
    """Raise the next fee for those who renew automatically, and warn everyone whose time is nearly up."""
    sent = 0
    for m in db.scalars(select(Membership).where(Membership.cancelled_reason.is_(None)).with_for_update()):
        periods = _periods(db, m.id)
        if not periods or not today <= periods[-1].ends <= today + timedelta(days=3):
            continue
        last = periods[-1]
        if m.reminded_for == last.ends or billing.state(db, last.document_id) != "paid":
            continue
        m.reminded_for = last.ends
        plan = db.get(MembershipPlan, m.plan_id)
        if m.auto_renew:
            previous = db.get(SalesDocument, last.document_id)
            _bill_period(db, tenant_id, previous.cashier_id, m, last.ends + timedelta(days=1))
        phone = db.get(Customer, m.customer_id).phone
        if phone:
            notify.customer(db, tenant_id, "membership.ending", phone=phone, plan=plan.name, date=f"{last.ends:%d %b}",
                            action="Your renewal is ready to pay." if m.auto_renew else "Ask us to renew.")
            sent += 1
    return sent
