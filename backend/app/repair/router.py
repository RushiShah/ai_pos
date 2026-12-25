"""Work orders: intake, diagnosis, approval, parts, and a bill when the job is ready."""
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.notify import service as notify
from app.auth.deps import CurrentCtx, Db
from app.auth.schemas import Name
from app.catalog import pricing
from app.catalog.models import Product
from app.core.context import Ctx
from app.core.errors import not_found
from app.core.types import Money, Quantity
from app.customers.models import Customer
from app.modules import billing, common
from app.modules.router import requires_module
from app.payments import service as payments
from app.repair.models import RepairEvent, RepairJob
from app.sales.models import SalesDocument
from app.tenants.models import Tenant
from app.users.models import User

router = APIRouter(prefix="/repairs", tags=["repairs"], dependencies=[requires_module("repair")])

MOVES = {  # where each state may go by hand; an estimate is what leads to awaiting_approval
    "received": ("diagnosing", "cancelled"),
    "diagnosing": ("cancelled",),
    "awaiting_approval": ("approved", "declined", "cancelled"),
    "approved": ("in_repair", "cancelled"),
    "declined": ("collected", "cancelled"),
    "in_repair": ("ready", "cancelled"),
    "ready": ("collected",),
}
OPEN = ("received", "diagnosing", "awaiting_approval", "approved", "in_repair")


class JobIn(BaseModel):
    branch_id: UUID
    customer_id: UUID
    device: Name
    serial: str = Field("", max_length=100)
    problem: str = Field(min_length=1, max_length=1000)
    technician_id: UUID | None = None


class LineIn(BaseModel):
    product_id: UUID
    quantity: Quantity
    unit_price: Money | None = None  # the list price when not given; zero for warranty parts


class Estimate(BaseModel):
    diagnosis: str = Field(min_length=1, max_length=2000)
    lines: list[LineIn] = Field(max_length=100)


class Move(BaseModel):
    status: Literal["diagnosing", "approved", "declined", "in_repair", "ready", "collected", "cancelled"]
    note: str = Field("", max_length=500)
    warranty_days: int = Field(0, ge=0, le=3650)


class Assign(BaseModel):
    technician_id: UUID


def _total(job: RepairJob) -> Decimal:
    return sum((Decimal(x["quantity"]) * Decimal(x["unit_price"]) for x in job.lines), Decimal(0))


def _show(db: Session, job: RepairJob, detail: bool = True) -> dict:
    customer = db.get(Customer, job.customer_id)
    technician = job.technician_id and db.get(User, job.technician_id)
    state = billing.state(db, job.document_id)
    out = {"id": job.id, "number": job.number, "branch_id": job.branch_id, "customer_id": job.customer_id,
           "customer": customer.name, "device": job.device, "serial": job.serial, "problem": job.problem,
           "diagnosis": job.diagnosis, "status": job.status, "technician_id": job.technician_id,
           "technician": technician.name if technician else None, "lines": job.lines,
           "estimate_total": payments.money(db, job.tenant_id, _total(job)), "warranty_until": job.warranty_until,
           "under_warranty": job.under_warranty, "payment": state, "received_at": job.created_at,
           "bill": billing.summary(db, db.get(SalesDocument, job.document_id)) if state == "billed" else None}
    if detail:
        out["events"] = [{"status": e.status, "note": e.note, "at": e.created_at, "by": db.get(User, e.user_id).name}
                         for e in db.scalars(select(RepairEvent).where(RepairEvent.job_id == job.id)
                                             .order_by(RepairEvent.created_at, RepairEvent.id))]
        out["history"] = [] if not job.serial else [
            {"id": j.id, "number": j.number, "status": j.status, "problem": j.problem,
             "warranty_until": j.warranty_until}
            for j in db.scalars(select(RepairJob).where(RepairJob.serial == job.serial, RepairJob.id != job.id,
                                                        RepairJob.created_at < job.created_at)
                                .order_by(RepairJob.created_at.desc()))]
    return out


def _event(db: Session, ctx: Ctx, job: RepairJob, status: str, note: str = "") -> None:
    job.status = status
    db.add(RepairEvent(tenant_id=ctx.tenant_id, job_id=job.id, status=status, note=note, user_id=ctx.user_id))
    db.flush()
    common.record(db, ctx, f"repair.{status}", "repair_job", job.id, note=note)


def _tell(db: Session, job: RepairJob, key: str, **values) -> None:
    phone = db.get(Customer, job.customer_id).phone
    if phone:
        notify.customer(db, job.tenant_id, key, phone=phone, business=db.get(Tenant, job.tenant_id).name,
                        number=job.number, **values)


@router.post("", status_code=201)
def intake(data: JobIn, ctx: CurrentCtx, db: Db):
    branch = common.branch(db, ctx, data.branch_id, "sales.create")
    buyer = common.customer(db, data.customer_id)
    if data.technician_id and db.get(User, data.technician_id) is None:
        raise not_found()
    serial = data.serial.strip()
    covered = bool(serial and db.scalar(select(RepairJob.id).where(
        RepairJob.serial == serial, RepairJob.warranty_until >= date.today()).limit(1)))
    common.lock(db, f"repairs:{ctx.tenant_id}")
    count = db.scalar(select(func.count()).select_from(RepairJob))
    job = RepairJob(tenant_id=ctx.tenant_id, number=f"R-{count + 1:05d}", branch_id=branch.id, customer_id=buyer.id,
                    device=data.device, serial=serial, problem=data.problem, diagnosis="", status="received",
                    technician_id=data.technician_id, lines=[], warranty_days=0, under_warranty=covered)
    db.add(job)
    db.flush()
    _event(db, ctx, job, "received")
    return _show(db, job)


@router.get("")
def jobs(ctx: CurrentCtx, db: Db, branch_id: UUID, open: bool = False, search: str = ""):
    common.branch(db, ctx, branch_id, "sales.view")
    query = select(RepairJob).where(RepairJob.branch_id == branch_id)
    if open:
        query = query.where(RepairJob.status.in_((*OPEN, "ready", "declined")))
    if search:
        query = query.where(RepairJob.number.icontains(search, autoescape=True)
                            | RepairJob.serial.icontains(search, autoescape=True)
                            | RepairJob.device.icontains(search, autoescape=True))
    return [_show(db, j, detail=False) for j in db.scalars(query.order_by(RepairJob.created_at.desc()).limit(500))]


def _get(db: Session, ctx: Ctx, id: UUID, permission: str = "sales.create") -> RepairJob:
    job = db.get(RepairJob, id, with_for_update=True)
    if job is None:
        raise not_found()
    common.branch(db, ctx, job.branch_id, permission)
    return job


@router.get("/{id}")
def one(id: UUID, ctx: CurrentCtx, db: Db):
    return _show(db, _get(db, ctx, id, "sales.view"))


@router.post("/{id}/assign")
def assign(id: UUID, data: Assign, ctx: CurrentCtx, db: Db):
    job = _get(db, ctx, id)
    if db.get(User, data.technician_id) is None:
        raise not_found()
    job.technician_id = data.technician_id
    common.record(db, ctx, "repair.assign", "repair_job", id, technician=str(data.technician_id))
    db.flush()
    return _show(db, job)


@router.post("/{id}/estimate")
def estimate(id: UUID, data: Estimate, ctx: CurrentCtx, db: Db):
    """Parts and labour. Raising the price after approval asks the customer again."""
    job = _get(db, ctx, id)
    if job.status not in OPEN:
        raise common.conflict(f"This job is {job.status}")
    lines = []
    for line in data.lines:
        product = db.get(Product, line.product_id)
        if product is None or product.archived_at:
            raise not_found()
        price = line.unit_price if line.unit_price is not None else pricing.price_for(db, product,
                                                                                     branch_id=job.branch_id)
        lines.append({"product_id": str(product.id), "name": product.name, "quantity": billing.plain(line.quantity),
                      "unit_price": f"{price:.4f}"})
    before, approved = _total(job), job.status in ("approved", "in_repair")
    job.lines, job.diagnosis = lines, data.diagnosis
    if not approved or _total(job) > before:
        _event(db, ctx, job, "awaiting_approval", data.diagnosis)
        _tell(db, job, "repair.estimate", total=payments.money(db, job.tenant_id, _total(job)))
    db.flush()
    return _show(db, job)


@router.post("/{id}/status")
def move(id: UUID, data: Move, ctx: CurrentCtx, db: Db):
    job = _get(db, ctx, id)
    if data.status not in MOVES.get(job.status, ()):
        raise common.conflict(f"A job that is {job.status.replace('_', ' ')} cannot become {data.status.replace('_', ' ')}")
    if data.status == "ready":
        job.warranty_days = data.warranty_days
        if job.lines:
            lines = [(db.get(Product, x["product_id"]), Decimal(x["quantity"]), Decimal(x["unit_price"]))
                     for x in job.lines]
            job.document_id = billing.raise_bill(
                db, ctx.tenant_id, ctx.user_id, job.branch_id, lines, customer_id=job.customer_id,
                salesperson_id=job.technician_id, note=f"{job.number} {job.device}").id
        _tell(db, job, "repair.ready", device=job.device)
    if data.status == "collected" and job.status == "ready":
        if billing.state(db, job.document_id) == "billed":
            raise common.conflict("Take payment at the till first")
        if job.warranty_days:
            job.warranty_until = date.today() + timedelta(days=job.warranty_days)
    _event(db, ctx, job, data.status, data.note)
    return _show(db, job)
