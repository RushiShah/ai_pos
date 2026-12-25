"""Setting up and testing the devices on a register, and the till's use of them."""
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.access import service as access
from app.audit import service as audit
from app.auth.deps import CurrentCtx, Db
from app.auth.schemas import Name
from app.core.context import Ctx
from app.core.db import session_scope
from app.core.errors import AppError, not_found
from app.core.model import now
from app.hardware import service
from app.hardware.models import DeviceJob, RegisterDevice
from app.org.models import Register
from app.payments.models import Payment
from app.pos import devices as tills
from app.sales.ingest import may
from app.sales.models import Sale
from app.sales.router import receipt_text
from app.settings_ import service as settings
from app.users.models import User

router = APIRouter(tags=["hardware"])

TESTS = {"printer": "Test page", "kitchen_printer": "Test ticket", "label_printer": "Test label",
         "cash_drawer": "Open drawer (test)", "customer_display": "Welcome",
         "payment_terminal": "Test payment (simulated)", "scale": "Weight 0.500 kg (simulated)",
         "rfid": "Tags read: SIM-0001, SIM-0002 (simulated)"}


class DeviceIn(BaseModel):
    register_id: UUID
    kind: service.Kind
    name: Name
    station_id: UUID | None = None


class DeviceChange(BaseModel):
    name: Name | None = None
    simulate: service.Behaviour | None = None


class ReceiptIn(BaseModel):
    sale_id: UUID


class DrawerIn(BaseModel):
    cashier_id: UUID
    approved_by: UUID | None = None
    sale_id: UUID | None = None
    reason: str = Field("", max_length=200)


def _device(d: RegisterDevice) -> dict:
    return {"id": d.id, "register_id": d.register_id, "kind": d.kind, "name": d.name, "station_id": d.station_id,
            "simulate": d.simulate, "status": d.status, "last_error": d.last_error}


def _job(j: DeviceJob) -> dict:
    return {"id": j.id, "device_id": j.device_id, "content": j.content, "status": j.status, "error": j.error,
            "attempts": j.attempts, "created_at": j.created_at}


def _register(db: Session, ctx: Ctx, register_id: UUID, permission: str) -> Register:
    row = db.get(Register, register_id)
    if row is None:
        raise not_found()
    access.require(db, ctx, permission, access.Scope("register", register_id))
    return row


def _found(db: Session, ctx: Ctx, id: UUID, permission: str) -> RegisterDevice:
    row = db.get(RegisterDevice, id)
    if row is None or row.archived_at:
        raise not_found()
    _register(db, ctx, row.register_id, permission)
    return row


def _record(db: Session, ctx: Ctx, action: str, id: UUID, **after) -> None:
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action=action, entity_type="register_device",
                 entity_id=id, after=after or None, ip=ctx.ip)


@router.get("/hardware/devices")
def list_devices(register_id: UUID, ctx: CurrentCtx, db: Db):
    _register(db, ctx, register_id, "registers.view")
    return [_device(d) for d in service.devices(db, register_id)]


@router.post("/hardware/devices", status_code=201)
def add_device(data: DeviceIn, ctx: CurrentCtx, db: Db):
    _register(db, ctx, data.register_id, "registers.edit")
    row = RegisterDevice(tenant_id=ctx.tenant_id, **data.model_dump(), simulate="ok", status="not_tested",
                         last_error="")
    db.add(row)
    db.flush()
    _record(db, ctx, "hardware.add", row.id, kind=row.kind, name=row.name)
    return _device(row)


@router.patch("/hardware/devices/{id}")
def change_device(id: UUID, data: DeviceChange, ctx: CurrentCtx, db: Db):
    row = _found(db, ctx, id, "registers.edit")
    changes = data.model_dump(exclude_none=True)
    for key, value in changes.items():
        setattr(row, key, value)
    db.flush()
    _record(db, ctx, "hardware.change", id, **changes)
    return _device(row)


@router.delete("/hardware/devices/{id}", status_code=204)
def remove_device(id: UUID, ctx: CurrentCtx, db: Db):
    _found(db, ctx, id, "registers.edit").archived_at = now()
    _record(db, ctx, "hardware.remove", id)


@router.post("/hardware/devices/{id}/test", status_code=201)
def test_device(id: UUID, ctx: CurrentCtx, db: Db):
    row = _found(db, ctx, id, "registers.edit")
    return _job(service.send(db, row, TESTS[row.kind]))


@router.get("/hardware/jobs")
def jobs(device_id: UUID, ctx: CurrentCtx, db: Db):
    _found(db, ctx, device_id, "registers.view")
    return [_job(j) for j in db.scalars(select(DeviceJob).where(DeviceJob.device_id == device_id)
                                        .order_by(DeviceJob.id.desc()).limit(50))]


@router.post("/hardware/jobs/{id}/retry")
def retry_job(id: UUID, ctx: CurrentCtx, db: Db):
    job = db.get(DeviceJob, id, with_for_update=True)
    if job is None:
        raise not_found()
    _found(db, ctx, job.device_id, "registers.edit")
    if job.status != "failed":
        raise AppError(409, "conflict", "Only a failed job can be tried again")
    return _job(service.retry(db, job))


# --- from the till ---

def _working(till: tills.Till) -> tills.Till:
    if till.revoked:
        raise AppError(401, "device_revoked", "This till has been switched off by an administrator")
    return till


Till = Depends(tills.identify)


def _attached(db: Session, till: tills.Till, kind: str, what: str) -> RegisterDevice:
    found = service.first(db, till.register_id, kind)
    if found is None:
        raise AppError(404, "no_device", f"No {what} is set up for this till")
    return found


def _sale(db: Session, till: tills.Till, id: UUID) -> Sale:
    sale = db.get(Sale, id)
    if sale is None or sale.register_id != till.register_id:
        raise AppError(404, "not_found", "That sale has not reached the server yet")
    return sale


@router.post("/pos/hardware/receipt", status_code=201)
def print_receipt(data: ReceiptIn, till: tills.Till = Till):
    _working(till)
    with session_scope(till.tenant_id) as db:
        printer = _attached(db, till, "printer", "receipt printer")
        sale = _sale(db, till, data.sale_id)
        width = settings.get(db, "print.receipt_width", branch_id=sale.branch_id)
        return _job(service.send(db, printer, service.fit(receipt_text(db, sale), width)))


@router.post("/pos/hardware/drawer", status_code=201)
def open_drawer(data: DrawerIn, till: tills.Till = Till):
    """Opens freely for a sale that took cash. Any other opening needs a reason and, by default, an approver."""
    _working(till)
    with session_scope(till.tenant_id) as db:
        drawer = _attached(db, till, "cash_drawer", "cash drawer")
        scope = access.Scope("register", till.register_id)
        if db.get(User, data.cashier_id) is None or not may(db, till.tenant_id, data.cashier_id, "sales.create", scope):
            raise AppError(403, "forbidden", "You may not use this till")
        cash = data.sale_id is not None and db.scalar(select(Payment.id).where(
            Payment.sale_id == _sale(db, till, data.sale_id).id, Payment.method == "cash").limit(1)) is not None
        if not cash:
            register = db.get(Register, till.register_id)
            rule = settings.get(db, "pos.drawer_no_sale", branch_id=register.branch_id)
            approved = any(who and may(db, till.tenant_id, who, "sales.approve", scope)
                           for who in (data.cashier_id, data.approved_by))
            if rule == "never" or (rule == "approver" and not approved):
                raise AppError(403, "approval_required", "A manager must approve opening the drawer without a sale")
            if not data.reason.strip():
                raise AppError(422, "reason_required", "Say why the drawer is being opened")
        job = service.send(db, drawer, "Open drawer" + (f" ({data.reason.strip()})" if data.reason.strip() else ""))
        audit.record(db, tenant_id=till.tenant_id, actor_id=data.cashier_id, action="drawer.open",
                     entity_type="cash_drawer", entity_id=drawer.id,
                     after={"reason": data.reason, "sale_id": str(data.sale_id or ""),
                            "approved_by": str(data.approved_by or "")})
        return _job(job)
