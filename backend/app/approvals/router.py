from datetime import timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.access import schemas as access_schemas
from app.access import service as access
from app.approvals import service
from app.audit import service as audit
from app.auth import service as auth
from app.auth.deps import CurrentCtx, Db
from app.auth.schemas import Name
from app.core.errors import AppError
from app.core.model import now
from app.org.router import serialise

router = APIRouter(tags=["approvals"])


class Pin(BaseModel):
    pin: str = Field(pattern=r"^\d{4,8}$")
    password: str = Field(max_length=200)


class ApprovalIn(BaseModel):
    action: Name
    permission: str
    scope_type: Literal["tenant", "legal_entity", "branch", "warehouse", "register"] = "tenant"
    scope_id: UUID | None = None
    payload: dict


class Decision(BaseModel):
    decision: Literal["approve", "reject"]
    approver_email: str = Field(max_length=200)
    pin: str = Field(max_length=8)


class Elevation(access_schemas.AssignmentIn):
    user_id: UUID
    minutes: int = Field(ge=1, le=480)
    reason: Name


@router.put("/me/pin", status_code=204)
def set_pin(data: Pin, ctx: CurrentCtx, db: Db):
    auth.set_pin(db, ctx, data.pin, data.password)


@router.get("/approvals")
def list_approvals(ctx: CurrentCtx, db: Db):
    return [serialise(a) for a in service.pending(db, ctx)]


@router.post("/approvals", status_code=201)
def create(data: ApprovalIn, ctx: CurrentCtx, db: Db):
    scope = access.Scope(data.scope_type, data.scope_id) if data.scope_id else None
    return serialise(service.request(db, ctx, data.action, data.permission, scope, data.payload))


@router.post("/approvals/{approval_id}/decide")
def decide(approval_id: UUID, data: Decision, ctx: CurrentCtx, db: Db):
    return serialise(service.decide(db, ctx, approval_id, data.decision == "approve",
                                    data.approver_email.lower(), data.pin))


@router.post("/elevations", status_code=201)
def elevate(data: Elevation, ctx: CurrentCtx, db: Db):
    if data.user_id == ctx.user_id:
        raise AppError(403, "self_approval", "You cannot elevate yourself")
    expires = now() + timedelta(minutes=data.minutes)
    access.add_assignment(db, ctx, data.user_id, data.role_id, data.scope_type, data.scope_id, expires)
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action="user.elevate", entity_type="user",
                 entity_id=data.user_id, after={"role_id": data.role_id, "expires_at": expires,
                                                "reason": data.reason}, ip=ctx.ip)
    return {"expires_at": expires}


@router.get("/users/{user_id}/effective-access")
def effective_access(user_id: UUID, ctx: CurrentCtx, db: Db):
    if user_id != ctx.user_id and access.allowed_ids(db, ctx, "users.view", "branch") == set():
        raise AppError(403, "forbidden", "You do not have permission to do this")
    return access.effective(db, user_id)
