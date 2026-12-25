from dataclasses import asdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.subscriptions import service as subscriptions
from app.access import service as access
from app.audit import service as audit
from app.core.context import Ctx
from app.core.errors import AppError, not_found
from app.modules.manifest import MODULES, PLANS
from app.modules.models import ModuleActivation
from app.tenants.models import Tenant


def active_keys(db: Session) -> set[str]:
    return set(db.scalars(select(ModuleActivation.module_key).where(ModuleActivation.active)))


def listing(db: Session) -> list[dict]:
    active = active_keys(db)
    return [{**asdict(m), "active": m.key in active} for m in MODULES.values()]


def set_active(db: Session, ctx: Ctx, key: str, active: bool) -> None:
    access.require(db, ctx, "modules.administer")
    module = MODULES.get(key)
    if module is None:
        raise not_found()
    # lock the tenant so two changes cannot break a dependency between them
    tenant = db.get(Tenant, ctx.tenant_id, with_for_update=True)
    current = active_keys(db)
    if active:
        if not module.available:
            raise AppError(409, "not_available", "This module is not available yet")
        if PLANS.index(tenant.plan) < PLANS.index(module.min_plan):
            raise AppError(402, "plan_required", f"This module needs the {module.min_plan} plan")
        missing = [r for r in module.requires if r not in current]
        if missing:
            raise AppError(409, "missing_dependency", "Activate the required modules first", {"requires": missing})
        if key not in current:
            subscriptions.require_room(db, ctx.tenant_id, "modules")
    else:
        dependents = sorted(m.key for m in MODULES.values() if key in m.requires and m.key in current)
        if dependents:
            raise AppError(409, "has_dependents", "Other modules need this one", {"required_by": dependents})
    row = db.scalar(select(ModuleActivation).where(ModuleActivation.module_key == key))
    if row is None:
        row = ModuleActivation(tenant_id=ctx.tenant_id, module_key=key)
        db.add(row)
    row.active = active
    db.flush()
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id,
                 action="module.activate" if active else "module.deactivate", entity_type="module",
                 entity_id=row.id, after={"module": key}, ip=ctx.ip)
