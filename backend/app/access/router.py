from uuid import UUID

from fastapi import APIRouter
from sqlalchemy import select

from app.access import catalog, schemas, service
from app.access.models import Role, RoleAssignment
from app.auth.deps import CurrentCtx, Db
from app.core.errors import AppError
from app.users import service as users

router = APIRouter(tags=["access"])


def _out(role: Role) -> schemas.RoleOut:
    return schemas.RoleOut(id=role.id, name=role.name, is_template=role.is_template,
                           permissions=sorted(service.permissions_of(role)))


def _require_anywhere(db, ctx, permission: str):
    if service.allowed_ids(db, ctx, permission, "branch") == set():
        raise AppError(403, "forbidden", "You do not have permission to do this")


@router.get("/permissions")
def permissions(ctx: CurrentCtx) -> list[str]:
    return sorted(catalog.all_permissions())


@router.get("/roles")
def roles(ctx: CurrentCtx, db: Db) -> list[schemas.RoleOut]:
    _require_anywhere(db, ctx, "roles.view")
    return [_out(r) for r in db.scalars(select(Role).order_by(Role.name))]


@router.post("/roles", status_code=201)
def create_role(data: schemas.RoleIn, ctx: CurrentCtx, db: Db) -> schemas.RoleOut:
    return _out(service.save_role(db, ctx, data.name, data.permissions))


@router.put("/roles/{role_id}")
def update_role(role_id: UUID, data: schemas.RoleIn, ctx: CurrentCtx, db: Db) -> schemas.RoleOut:
    return _out(service.save_role(db, ctx, data.name, data.permissions, role_id))


@router.get("/users/{user_id}/assignments")
def assignments(user_id: UUID, ctx: CurrentCtx, db: Db) -> list[schemas.AssignmentIn]:
    users.require_inspectable(db, ctx, user_id)
    rows = db.scalars(select(RoleAssignment).where(RoleAssignment.user_id == user_id))
    return [schemas.AssignmentIn.model_validate(r, from_attributes=True) for r in rows]


@router.put("/users/{user_id}/assignments")
def put_assignments(user_id: UUID, data: list[schemas.AssignmentIn], ctx: CurrentCtx, db: Db):
    service.set_assignments(db, ctx, user_id, data)
    return {"ok": True}
