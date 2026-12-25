from uuid import UUID

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.access import service as access
from app.audit import service as audit
from app.auth import service as auth
from app.auth.deps import CurrentCtx, Db
from app.auth.schemas import Name
from app.core.db import session_scope
from app.core.errors import AppError, not_found
from app.core.model import now
from app.org.models import Device, Register
from app.pos import bootstrap, devices

router = APIRouter(tags=["till"])


class Enrol(BaseModel):
    register_id: UUID
    name: Name


class TillPin(BaseModel):
    pin: str = Field(pattern=r"^\d{6,12}$")
    password: str = Field(max_length=200)


@router.put("/me/till-pin", status_code=204)
def set_till_pin(data: TillPin, ctx: CurrentCtx, db: Db):
    auth.set_till_pin(db, ctx, data.pin, data.password)


@router.post("/pos/devices", status_code=201)
def enrol(data: Enrol, ctx: CurrentCtx, db: Db):
    register = db.get(Register, data.register_id)
    if register is None or register.archived_at:
        raise not_found()
    access.require(db, ctx, "devices.create", access.Scope("register", register.id))
    device, token = devices.enrol(db, ctx.tenant_id, register.id, data.name)
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action="device.enrol", entity_type="device",
                 entity_id=device.id, after={"name": device.name, "register_id": register.id}, ip=ctx.ip)
    return {"id": device.id, "number": device.number, "token": token}


@router.post("/pos/devices/{id}/revoke")
def revoke(id: UUID, ctx: CurrentCtx, db: Db):
    device = db.get(Device, id)
    if device is None:
        raise not_found()
    access.require(db, ctx, "devices.edit", access.Scope("register", device.register_id))
    device.revoked_at = now()
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action="device.revoke", entity_type="device",
                 entity_id=device.id, ip=ctx.ip)
    return {"ok": True}


@router.get("/pos/bootstrap")
def get_bootstrap(till: devices.Till = Depends(devices.identify)):
    if till.revoked:
        raise AppError(401, "device_revoked", "This till has been switched off by an administrator")
    with session_scope(till.tenant_id) as db:
        return JSONResponse(bootstrap.build(db, till))  # already plain: do not walk it all again
