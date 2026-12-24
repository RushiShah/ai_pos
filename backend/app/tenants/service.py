from fastapi.encoders import jsonable_encoder
from sqlalchemy import text, update
from sqlalchemy.orm import Session

from app.access import service as access
from app.audit import service as audit
from app.auth import service as auth
from app.auth.models import SessionRow
from app.core.context import Ctx
from app.core.model import now
from app.tenants.models import Tenant

SECRET_COLUMNS = {"password_hash", "pin_hash", "mfa_secret", "mfa_last_step", "token_hash", "csrf_token", "till_pin"}
NOT_EXPORTED = {"auth_tokens"}


def export(db: Session, ctx: Ctx) -> dict:
    access.require(db, ctx, "tenant.export")
    names = db.execute(text(
        "SELECT table_name FROM information_schema.columns "
        "WHERE table_schema = 'public' AND column_name = 'tenant_id' ORDER BY table_name")).scalars().all()
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action="tenant.export", entity_type="tenant",
                 entity_id=ctx.tenant_id, ip=ctx.ip)
    db.flush()
    tables = {}
    for name in names:
        if name in NOT_EXPORTED:
            continue
        # the explicit filter matters: the sign-in tables have no row-level security
        rows = db.execute(text(f'SELECT * FROM "{name}" WHERE tenant_id = :t'), {"t": ctx.tenant_id}).mappings()
        tables[name] = [{k: v for k, v in row.items() if k not in SECRET_COLUMNS} for row in rows]
    tenant = db.get(Tenant, ctx.tenant_id)
    return jsonable_encoder({
        "tenant": {c.key: getattr(tenant, c.key) for c in Tenant.__table__.columns}, "tables": tables})


def close(db: Session, ctx: Ctx, password: str) -> None:
    access.require(db, ctx, "tenant.administer")
    auth.confirm_password(db, ctx.user_id, password)
    db.get(Tenant, ctx.tenant_id).status = "closed"
    db.execute(update(SessionRow).where(SessionRow.tenant_id == ctx.tenant_id, SessionRow.revoked_at.is_(None))
               .values(revoked_at=now()))
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action="tenant.close", entity_type="tenant",
                 entity_id=ctx.tenant_id, ip=ctx.ip)
