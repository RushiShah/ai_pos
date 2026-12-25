"""The same list/get/create/update/archive for each level of the organisation."""
from dataclasses import dataclass
from uuid import UUID

from fastapi import APIRouter
from fastapi.encoders import jsonable_encoder
from sqlalchemy import select

from app.subscriptions import service as subscriptions
from app.access import service as access
from app.audit import service as audit
from app.auth.deps import CurrentCtx, Db
from app.core.errors import AppError, not_found
from app.core.model import now
from app.org import schemas, scopes
from app.org.models import Branch, Device, LegalEntity, Register, Warehouse
from app.tenants.models import Tenant

router = APIRouter(tags=["organisation"])


@dataclass(frozen=True)
class Resource:
    path: str
    entity: str
    permission: str
    model: type
    create: type
    patch: type
    level: str           # scope level that controls visibility
    column: str          # column of `model` holding that scope's id
    parent: tuple | None  # (field in the create body, scope level)


RESOURCES = [
    Resource("legal-entities", "legal_entity", "legal_entities", LegalEntity, schemas.LegalEntityIn,
             schemas.LegalEntityPatch, "legal_entity", "id", None),
    Resource("branches", "branch", "branches", Branch, schemas.BranchIn, schemas.BranchPatch, "branch", "id",
             ("legal_entity_id", "legal_entity")),
    Resource("warehouses", "warehouse", "warehouses", Warehouse, schemas.WarehouseIn, schemas.NamePatch,
             "warehouse", "id", ("branch_id", "branch")),
    Resource("registers", "register", "registers", Register, schemas.RegisterIn, schemas.CodedPatch,
             "register", "id", ("branch_id", "branch")),
    Resource("devices", "device", "devices", Device, schemas.DeviceIn, schemas.NamePatch, "register",
             "register_id", ("register_id", "register")),
]


def serialise(row) -> dict:
    return jsonable_encoder({c.key: getattr(row, c.key) for c in row.__table__.columns if c.key not in ("tenant_id", "token_hash")})


def add_routes(res: Resource) -> None:
    def visible(db, ctx):
        query = select(res.model).where(res.model.archived_at.is_(None))
        allowed = access.allowed_ids(db, ctx, f"{res.permission}.view", res.level)
        if allowed is not None:
            query = query.where(getattr(res.model, res.column).in_(allowed))
        return query

    def fetch(db, ctx, id: UUID, action: str | None = None):
        row = db.scalar(visible(db, ctx).where(res.model.id == id))
        if row is None:
            raise not_found()
        if action:
            access.require(db, ctx, f"{res.permission}.{action}",
                           access.Scope(res.level, getattr(row, res.column)))
        return row

    def record(db, ctx, row, verb, before=None, after=None):
        audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action=f"{res.entity}.{verb}",
                     entity_type=res.entity, entity_id=row.id, before=before, after=after, ip=ctx.ip)

    def list_rows(ctx: CurrentCtx, db: Db):
        return [serialise(r) for r in db.scalars(visible(db, ctx).order_by(res.model.id))]

    def get_row(id: UUID, ctx: CurrentCtx, db: Db):
        return serialise(fetch(db, ctx, id))

    def create_row(data: res.create, ctx: CurrentCtx, db: Db):
        values = data.model_dump()
        for field in ("holidays",):
            if field in values:
                values[field] = jsonable_encoder(values[field])
        scope = None
        if res.parent:
            field, level = res.parent
            parent = db.get(scopes.MODELS[level], values[field])
            if parent is None or parent.archived_at:
                raise not_found()
            scope = access.Scope(level, values[field])
        if not access.can(db, ctx, f"{res.permission}.create", scope):
            # do not reveal parents outside the caller's scope
            if scope and values[res.parent[0]] not in (access.allowed_ids(db, ctx, f"{res.permission}.view",
                                                                         scope.type) or set()):
                raise not_found()
            raise AppError(403, "forbidden", "You do not have permission to do this")
        if res.model in (Branch, Register):
            subscriptions.require_room(db, ctx.tenant_id, res.path)
        if res.model is Branch and values["timezone"] is None:
            values["timezone"] = db.get(Tenant, ctx.tenant_id).timezone
        row = res.model(tenant_id=ctx.tenant_id, **values)
        db.add(row)
        db.flush()
        record(db, ctx, row, "create", after=serialise(row))
        return serialise(row)

    def update_row(id: UUID, data: res.patch, ctx: CurrentCtx, db: Db):
        row = fetch(db, ctx, id, "edit")
        before = serialise(row)
        for field, value in data.model_dump(exclude_unset=True).items():
            setattr(row, field, jsonable_encoder(value) if field == "holidays" else value)
        db.flush()
        record(db, ctx, row, "update", before=before, after=serialise(row))
        return serialise(row)

    def archive_row(id: UUID, ctx: CurrentCtx, db: Db):
        row = fetch(db, ctx, id, "edit")
        row.archived_at = now()
        db.flush()
        record(db, ctx, row, "archive")
        return {"ok": True}

    base = f"/{res.path}"
    router.add_api_route(base, list_rows, methods=["GET"], name=f"list_{res.entity}")
    router.add_api_route(base, create_row, methods=["POST"], status_code=201, name=f"create_{res.entity}")
    router.add_api_route(base + "/{id}", get_row, methods=["GET"], name=f"get_{res.entity}")
    router.add_api_route(base + "/{id}", update_row, methods=["PATCH"], name=f"update_{res.entity}")
    router.add_api_route(base + "/{id}/archive", archive_row, methods=["POST"], name=f"archive_{res.entity}")


for _resource in RESOURCES:
    add_routes(_resource)
