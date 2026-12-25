from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy import select

from app.notify import service as notify
from app.access import service as access
from app.audit import service as audit
from app.auth.deps import CurrentCtx, Db
from app.core.db import session_scope
from app.core.errors import AppError, not_found
from app.core.model import now
from app.core.types import Money
from app.org.models import Register
from app.payments.service import lock
from app.pos import devices
from app.shifts import service
from app.shifts.models import CashMovement, Shift
from app.users.models import User

router = APIRouter(tags=["shifts"])


# These four arrive from a till's queue, possibly hours late. They record what already happened.
class Open(BaseModel):
    id: UUID
    cashier_id: UUID
    opened_at: AwareDatetime
    opening_float: Money


class Movement(BaseModel):
    id: UUID
    shift_id: UUID
    cashier_id: UUID
    at: AwareDatetime
    kind: Literal["in", "out", "paid_in", "paid_out", "drawer"]
    amount: Money = Decimal(0)
    reason: str = Field(min_length=1, max_length=200)


class Close(BaseModel):
    shift_id: UUID
    cashier_id: UUID
    closed_at: AwareDatetime
    counted: Money
    note: str = Field("", max_length=500)


class OfficeClose(BaseModel):
    counted: Money
    note: str = Field("", max_length=500)


class Approve(BaseModel):
    note: str = Field("", max_length=500)


def _person(db, user_id: UUID) -> None:
    if db.get(User, user_id) is None:
        raise not_found()


def _mine(db, till: devices.Till, shift_id: UUID) -> Shift:
    shift = db.get(Shift, shift_id, with_for_update=True)
    if shift is None or shift.register_id != till.register_id:
        raise not_found()
    return shift


@router.post("/pos/shifts")
def open_shift(data: Open, till: devices.Till = Depends(devices.identify)):
    with session_scope(till.tenant_id) as db:
        lock(db, data.id)
        if db.scalar(select(Shift.id).where(Shift.id == data.id)) is None:
            _person(db, data.cashier_id)
            branch_id = db.get(Register, till.register_id).branch_id
            db.add(Shift(id=data.id, tenant_id=till.tenant_id, branch_id=branch_id, register_id=till.register_id,
                         opened_by=data.cashier_id, opened_at=data.opened_at, opening_float=data.opening_float))
            audit.record(db, tenant_id=till.tenant_id, actor_id=data.cashier_id, action="shift.open",
                         entity_type="shift", entity_id=data.id, after={"opening_float": str(data.opening_float)})
        return {"id": data.id}


@router.post("/pos/cash")
def move_cash(data: Movement, till: devices.Till = Depends(devices.identify)):
    if (data.kind == "drawer") != (data.amount == 0):
        raise AppError(422, "validation_error", "Enter an amount, except when only opening the drawer")
    with session_scope(till.tenant_id) as db:
        shift = _mine(db, till, data.shift_id)
        if db.scalar(select(CashMovement.id).where(CashMovement.id == data.id)) is None:
            _person(db, data.cashier_id)
            db.add(CashMovement(id=data.id, tenant_id=till.tenant_id, shift_id=shift.id, kind=data.kind,
                                amount=data.amount, reason=data.reason, made_by=data.cashier_id, made_at=data.at))
            audit.record(db, tenant_id=till.tenant_id, actor_id=data.cashier_id, action=f"cash.{data.kind}",
                         entity_type="shift", entity_id=shift.id,
                         after={"amount": str(data.amount), "reason": data.reason})
        return {"id": data.id}


@router.post("/pos/shifts/close")
def close_shift(data: Close, till: devices.Till = Depends(devices.identify)):
    with session_scope(till.tenant_id) as db:
        shift = _mine(db, till, data.shift_id)
        if shift.closed_at is None:
            _person(db, data.cashier_id)
            service.close(db, shift, by=data.cashier_id, at=data.closed_at, counted=data.counted, note=data.note)
            audit.record(db, tenant_id=till.tenant_id, actor_id=data.cashier_id, action="shift.close",
                         entity_type="shift", entity_id=shift.id, after={"counted": str(data.counted)})
            difference = service.summary(db, shift)["difference"]
            if Decimal(difference) != 0:
                notify.staff(db, till.tenant_id, "shifts.approve", "cash", "Drawer does not balance",
                             f"A shift closed {difference} away from the expected cash", link="/shifts",
                             branch_id=shift.branch_id, dedupe=f"shift:{shift.id}")
        elif shift.counted != data.counted:
            raise AppError(409, "already_closed", "This shift was already closed with a different count")
        return {"id": shift.id}


@router.get("/pos/shifts/{id}")
def till_report(id: UUID, till: devices.Till = Depends(devices.identify)):
    with session_scope(till.tenant_id) as db:
        if till.revoked:
            raise AppError(401, "device_revoked", "This till has been switched off by an administrator")
        shift = _mine(db, till, id)
        return service.hide_expected(db, shift, service.report(db, shift))


def _for_viewer(db, ctx, shift: Shift, out: dict) -> dict:
    """Someone who may sign the shift off may look before the count; the cashier may not."""
    if access.can(db, ctx, "shifts.approve", access.Scope("branch", shift.branch_id)):
        return out
    return service.hide_expected(db, shift, out)


def _visible(db, ctx, id: UUID, permission: str = "shifts.view") -> Shift:
    shift = db.get(Shift, id, with_for_update=permission != "shifts.view")
    if shift is None or not access.can(db, ctx, "shifts.view", access.Scope("branch", shift.branch_id)):
        raise not_found()
    access.require(db, ctx, permission, access.Scope("branch", shift.branch_id))
    return shift


@router.get("/shifts")
def shifts(ctx: CurrentCtx, db: Db):
    allowed = access.allowed_ids(db, ctx, "shifts.view", "branch")
    query = select(Shift)
    if allowed is not None:
        if not allowed:
            raise AppError(403, "forbidden", "You do not have permission to do this")
        query = query.where(Shift.branch_id.in_(allowed))
    return [_for_viewer(db, ctx, s, service.summary(db, s))
            for s in db.scalars(query.order_by(Shift.opened_at.desc()).limit(200))]


@router.get("/shifts/{id}")
def one(id: UUID, ctx: CurrentCtx, db: Db):
    shift = _visible(db, ctx, id)
    return _for_viewer(db, ctx, shift, service.report(db, shift))


@router.post("/shifts/{id}/close")
def office_close(id: UUID, data: OfficeClose, ctx: CurrentCtx, db: Db):
    """For a shift whose till is lost or broken."""
    shift = _visible(db, ctx, id, "shifts.approve")
    if shift.closed_at:
        raise AppError(409, "already_closed", "This shift is already closed")
    service.close(db, shift, by=ctx.user_id, at=now(), counted=data.counted, note=data.note)
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action="shift.close", entity_type="shift",
                 entity_id=shift.id, after={"counted": str(data.counted)}, ip=ctx.ip)
    return {"ok": True}


@router.post("/shifts/{id}/approve")
def approve(id: UUID, data: Approve, ctx: CurrentCtx, db: Db):
    shift = _visible(db, ctx, id, "shifts.approve")
    if shift.closed_at is None:
        raise AppError(409, "still_open", "Close the shift before signing it off")
    if shift.approved_at:
        raise AppError(409, "already_approved", "This shift is already signed off")
    note = data.note.strip() or shift.note
    if Decimal(service.summary(db, shift)["difference"]) and not note:
        raise AppError(422, "validation_error", "Explain the difference before signing off")
    shift.approved_by, shift.approved_at, shift.note = ctx.user_id, now(), note
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action="shift.approve", entity_type="shift",
                 entity_id=shift.id, after={"note": note}, ip=ctx.ip)
    return {"ok": True}
