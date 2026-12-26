from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import AwareDatetime, BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.access import service as access
from app.audit import service as audit
from app.auth.deps import CurrentCtx, Db
from app.auth.schemas import Name
from app.core.db import session_scope
from app.core.errors import AppError, not_found
from app.core.model import now
from app.core.sheets import csv_response
from app.core.types import Money, Rate
from app.finance import service as finance
from app.org.models import Branch, Register
from app.org.router import serialise
from app.payments import service as payments
from app.payments.router import till_guard
from app.pos import devices
from app.staff import service
from app.staff.models import (AttendanceCorrection, AttendanceEvent, CommissionRule, Employee, RotaEntry, Tip)
from app.users import service as users
from app.users.models import User

router = APIRouter(tags=["staff"])

Kind = Literal["in", "out", "break_start", "break_end"]
CLOCK = r"^([01]\d|2[0-3]):[0-5]\d$"


class EmployeeIn(BaseModel):
    job_title: str = Field("", max_length=100)
    status: Literal["active", "on_leave", "left"] = "active"
    pay_reference: str = Field("", max_length=100)
    hourly_rate: Money | None = None
    hired_on: date | None = None


class Clock(BaseModel):
    id: UUID
    branch_id: UUID
    kind: Kind


class TillClock(BaseModel):
    """From a till's queue, possibly hours late. It records what happened."""
    id: UUID
    user_id: UUID
    kind: Kind
    at: AwareDatetime


class CorrectionIn(BaseModel):
    user_id: UUID
    branch_id: UUID
    day: date
    worked_minutes: int = Field(ge=0, le=24 * 60)
    reason: str = Field(min_length=1, max_length=300)


class RotaIn(BaseModel):
    user_id: UUID
    branch_id: UUID
    day: date
    starts: str = Field(pattern=CLOCK)
    ends: str = Field(pattern=CLOCK)
    note: str = Field("", max_length=200)

    @model_validator(mode="after")
    def later(self):
        if self.ends <= self.starts:
            raise ValueError("The end time must be after the start time")
        return self


class RuleIn(BaseModel):
    name: Name
    percent: Rate
    product_id: UUID | None = None
    category_id: UUID | None = None
    user_id: UUID | None = None
    monthly_target: Money | None = None


class RulePatch(BaseModel):
    active: bool


class TipIn(BaseModel):
    id: UUID
    cashier_id: UUID
    user_id: UUID
    sale_id: UUID | None = None
    amount: Money = Field(gt=0)
    method: str = Field(min_length=1, max_length=50)
    at: AwareDatetime


def _branches(db: Session, ctx, permission: str) -> set | None:
    allowed = access.allowed_ids(db, ctx, permission, "branch")
    if allowed is not None and not allowed:
        raise AppError(403, "forbidden", "You do not have permission to do this")
    return allowed


def _exists(db: Session, model, id: UUID):
    row = db.get(model, id)
    if row is None:
        raise not_found()
    return row


def _names(db: Session) -> dict:
    return dict(db.execute(select(User.id, User.name)).all())


def _period(start: date, end: date) -> None:
    if not 0 <= (end - start).days <= 366:
        raise AppError(422, "validation_error", "Choose a period of up to a year")


def _event(db: Session, tenant_id, *, id, user_id, branch_id, kind, at, source) -> None:
    payments.lock(db, id)
    if db.scalar(select(AttendanceEvent.id).where(AttendanceEvent.id == id)) is None:
        db.add(AttendanceEvent(id=id, tenant_id=tenant_id, user_id=user_id, branch_id=branch_id, kind=kind, at=at,
                               source=source))


@router.get("/employees")
def employees(ctx: CurrentCtx, db: Db):
    _branches(db, ctx, "employees.view")
    profiles = {e.user_id: e for e in db.scalars(select(Employee))}
    pay = access.allowed_ids(db, ctx, "employees.edit", "branch") != set()

    def profile(user):
        row = profiles.get(user.id) or Employee(job_title="", status="active", pay_reference="")
        return {"id": user.id, "name": user.name, "email": user.email, "job_title": row.job_title,
                "status": row.status, "hired_on": row.hired_on,
                "pay_reference": row.pay_reference if pay else "",
                "hourly_rate": str(row.hourly_rate) if pay and row.hourly_rate is not None else None}

    return [profile(u) for u in db.scalars(users.visible(db, ctx).order_by(User.name, User.id))]


@router.put("/employees/{user_id}")
def save_employee(user_id: UUID, data: EmployeeIn, ctx: CurrentCtx, db: Db):
    _branches(db, ctx, "employees.edit")
    if db.scalar(users.visible(db, ctx).where(User.id == user_id)) is None:
        raise not_found()
    row = db.scalar(select(Employee).where(Employee.user_id == user_id))
    if row is None:
        row = Employee(tenant_id=ctx.tenant_id, user_id=user_id)
        db.add(row)
    for key, value in data.model_dump().items():
        setattr(row, key, value)
    db.flush()
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action="employee.save", entity_type="user",
                 entity_id=user_id, after=data.model_dump(mode="json"), ip=ctx.ip)
    return serialise(row)


@router.get("/attendance/me")
def my_attendance(ctx: CurrentCtx, db: Db):
    last = db.scalar(select(AttendanceEvent).where(AttendanceEvent.user_id == ctx.user_id)
                     .order_by(AttendanceEvent.at.desc(), AttendanceEvent.id.desc()).limit(1))
    return {"last": last and {"kind": last.kind, "at": last.at, "branch_id": last.branch_id},
            "branches": [{"id": b.id, "name": b.name} for b in db.scalars(select(Branch).order_by(Branch.name))]}


@router.post("/attendance/clock")
def clock(data: Clock, ctx: CurrentCtx, db: Db):
    _exists(db, Branch, data.branch_id)
    _event(db, ctx.tenant_id, id=data.id, user_id=ctx.user_id, branch_id=data.branch_id, kind=data.kind, at=now(),
           source="web")
    return {"ok": True}


@router.post("/pos/attendance")
def till_clock(data: TillClock, till: devices.Till = Depends(devices.identify)):
    with session_scope(till.tenant_id) as db:
        _exists(db, User, data.user_id)
        _event(db, till.tenant_id, id=data.id, user_id=data.user_id,
               branch_id=db.get(Register, till.register_id).branch_id, kind=data.kind, at=data.at, source="till")
    return {"ok": True}


@router.get("/timesheets")
def timesheets(start: date, end: date, ctx: CurrentCtx, db: Db, user_id: UUID | None = None,
               branch_id: UUID | None = None):
    allowed = _branches(db, ctx, "employees.view")
    _period(start, end)
    if branch_id:
        allowed = {branch_id} if allowed is None else allowed & {branch_id}
    names = _names(db)
    return [r | {"name": names.get(r["user_id"])} for r in service.timesheet(db, start, end, user_id, allowed)]


@router.post("/timesheets/corrections", status_code=201)
def correct(data: CorrectionIn, ctx: CurrentCtx, db: Db):
    _exists(db, User, data.user_id)
    _exists(db, Branch, data.branch_id)
    access.require(db, ctx, "employees.edit", access.Scope("branch", data.branch_id))
    finance.check_open(db, data.day)
    row = AttendanceCorrection(tenant_id=ctx.tenant_id, corrected_by=ctx.user_id, **data.model_dump())
    db.add(row)
    db.flush()
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action="attendance.correct", entity_type="user",
                 entity_id=data.user_id, after=data.model_dump(mode="json"), ip=ctx.ip)
    return serialise(row)


@router.get("/rota")
def rota(start: date, end: date, ctx: CurrentCtx, db: Db):
    allowed = _branches(db, ctx, "employees.view")
    query = select(RotaEntry).where(RotaEntry.day >= start, RotaEntry.day <= end)
    if allowed is not None:
        query = query.where(RotaEntry.branch_id.in_(allowed))
    names = _names(db)
    return [serialise(r) | {"name": names.get(r.user_id)}
            for r in db.scalars(query.order_by(RotaEntry.day, RotaEntry.starts).limit(2000))]


@router.post("/rota", status_code=201)
def plan(data: RotaIn, ctx: CurrentCtx, db: Db):
    _exists(db, User, data.user_id)
    _exists(db, Branch, data.branch_id)
    access.require(db, ctx, "employees.create", access.Scope("branch", data.branch_id))
    row = RotaEntry(tenant_id=ctx.tenant_id, **data.model_dump())
    db.add(row)
    db.flush()
    return serialise(row)


@router.delete("/rota/{id}")
def unplan(id: UUID, ctx: CurrentCtx, db: Db):
    row = _exists(db, RotaEntry, id)
    access.require(db, ctx, "employees.edit", access.Scope("branch", row.branch_id))
    db.delete(row)
    return {"ok": True}


def _rule(rule: CommissionRule) -> dict:
    return serialise(rule) | {"percent": f"{rule.percent.normalize():f}"}


@router.get("/commission-rules")
def rules(ctx: CurrentCtx, db: Db):
    _branches(db, ctx, "employees.view")
    return [_rule(r) for r in db.scalars(select(CommissionRule).order_by(CommissionRule.name).limit(500))]


@router.post("/commission-rules", status_code=201)
def add_rule(data: RuleIn, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "employees.edit")
    row = CommissionRule(tenant_id=ctx.tenant_id, **data.model_dump())
    db.add(row)
    db.flush()
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action="commission.create",
                 entity_type="commission_rule", entity_id=row.id, after=data.model_dump(mode="json"), ip=ctx.ip)
    return _rule(row)


@router.patch("/commission-rules/{id}")
def set_rule(id: UUID, data: RulePatch, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "employees.edit")
    row = _exists(db, CommissionRule, id)
    row.active = data.active
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action="commission.edit",
                 entity_type="commission_rule", entity_id=id, after=data.model_dump(), ip=ctx.ip)
    return _rule(row)


@router.post("/pos/tips")
def tip(data: TipIn, till: devices.Till = Depends(devices.identify)):
    with session_scope(till.tenant_id) as db:
        payments.lock(db, data.id)
        if db.scalar(select(Tip.id).where(Tip.id == data.id)) is None:
            register = till_guard(db, till, data.cashier_id)
            _exists(db, User, data.user_id)
            db.add(Tip(id=data.id, tenant_id=till.tenant_id, user_id=data.user_id, branch_id=register.branch_id,
                       sale_id=data.sale_id, amount=data.amount, method=data.method, recorded_by=data.cashier_id,
                       at=data.at))
    return {"ok": True}


def _money(db, ctx, rows: list[dict]) -> list[dict]:
    names = _names(db)
    for r in rows:
        for key in ("total", "commission", "tips"):
            r[key] = payments.money(db, ctx.tenant_id, r[key])
        r["name"] = names.get(r["user_id"])
    return sorted(rows, key=lambda r: r["name"] or "")


@router.get("/performance")
def performance(start: date, end: date, ctx: CurrentCtx, db: Db):
    allowed = _branches(db, ctx, "employees.view")
    _period(start, end)
    return _money(db, ctx, service.performance(db, start, end, allowed))


def payroll_rows(db: Session, tenant_id: UUID, start: date, end: date, allowed: set | None) -> list[dict]:
    """What a payroll system needs per person."""
    profiles = {e.user_id: e for e in db.scalars(select(Employee))}
    rows = service.performance(db, start, end, allowed)
    names = _names(db)
    out = []
    for r in sorted(rows, key=lambda r: names.get(r["user_id"]) or ""):
        profile = profiles.get(r["user_id"])
        hours = (Decimal(r["minutes"]) / 60).quantize(Decimal("0.01"), ROUND_HALF_UP)
        rate = profile and profile.hourly_rate
        money = lambda value: payments.money(db, tenant_id, value)  # noqa: E731
        out.append({"name": names.get(r["user_id"]), "pay_reference": profile.pay_reference if profile else "",
                    "job_title": profile.job_title if profile else "", "hours": hours,
                    "break_minutes": r["break_minutes"], "hourly_rate": "" if rate is None else money(rate),
                    "base_pay": "" if rate is None else money(rate * hours), "commission": money(r["commission"]),
                    "tips": money(r["tips"])})
    return out


@router.get("/payroll.csv")
def payroll(start: date, end: date, ctx: CurrentCtx, db: Db):
    """Hours, commission and tips for a payroll system. No statutory pay is calculated."""
    allowed = _branches(db, ctx, "employees.edit")
    _period(start, end)
    columns = ["name", "pay_reference", "job_title", "hours", "break_minutes", "hourly_rate", "base_pay",
               "commission", "tips"]
    rows = [[r[c] for c in columns] for r in payroll_rows(db, ctx.tenant_id, start, end, allowed)]
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action="payroll.export", entity_type="tenant",
                 entity_id=ctx.tenant_id, after={"start": str(start), "end": str(end)}, ip=ctx.ip)
    return csv_response(f"payroll-{start}-{end}.csv", columns, rows)
