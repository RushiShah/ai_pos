from fastapi import APIRouter

from app.access import service as access
from app.audit import service as audit
from app.auth.deps import CurrentCtx, Db
from app.org.router import serialise
from app.tenants import schemas
from app.tenants.models import Tenant

router = APIRouter(tags=["tenant"])


def _out(tenant: Tenant) -> dict:
    return serialise(tenant)


@router.get("/tenant")
def get_tenant(ctx: CurrentCtx, db: Db):
    return _out(db.get(Tenant, ctx.tenant_id))


@router.patch("/tenant")
def update_tenant(data: schemas.TenantPatch, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "tenant.edit")
    tenant = db.get(Tenant, ctx.tenant_id)
    changes = data.model_dump(exclude_unset=True, exclude_none=True)
    before = {k: getattr(tenant, k) for k in changes}
    for field, value in changes.items():
        if field == "branding":
            value = {**tenant.branding, **value}
        setattr(tenant, field, value)
    db.flush()
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action="tenant.update", entity_type="tenant",
                 entity_id=tenant.id, before=before, after=changes, ip=ctx.ip)
    return _out(tenant)
