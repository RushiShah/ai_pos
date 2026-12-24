from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import select

from app.access import service as access
from app.auth.deps import CurrentCtx, Db
from app.core.errors import AppError
from app.org.router import serialise
from app.settings_ import service
from app.settings_.models import SettingValue
from app.settings_.registry import DEFINITIONS

router = APIRouter(tags=["settings"])


class SettingIn(BaseModel):
    value: Any
    scope_type: Literal["tenant", "legal_entity", "branch", "register"] = "tenant"
    scope_id: UUID | None = None


@router.get("/settings")
def list_settings(ctx: CurrentCtx, db: Db):
    if access.allowed_ids(db, ctx, "settings.view", "branch") == set():
        raise AppError(403, "forbidden", "You do not have permission to do this")
    readable = [d for d in DEFINITIONS.values()
                if d.permission != "security.administer" or access.can(db, ctx, "security.view")]
    visible = {level: access.allowed_ids(db, ctx, "settings.view", level)
               for level in ("legal_entity", "branch", "register")}
    everywhere = visible["branch"] is None
    keys = {d.key for d in readable}
    return {
        "definitions": [{"key": d.key, "default": d.default, "scopes": d.scopes,
                         "schema": d.adapter.json_schema()} for d in readable],
        "values": [serialise(v) for v in db.scalars(select(SettingValue))
                   if v.key in keys and (everywhere or v.scope_id in visible.get(v.scope_type, set()))],
    }


@router.put("/settings/{key}")
def put_setting(key: str, data: SettingIn, ctx: CurrentCtx, db: Db):
    return {"value": service.put(db, ctx, key, data.value, data.scope_type, data.scope_id)}
