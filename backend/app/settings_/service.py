from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.access import service as access
from app.audit import service as audit
from app.core.context import Ctx
from app.core.errors import AppError, not_found
from app.org import scopes
from app.settings_.models import SettingValue
from app.settings_.registry import DEFINITIONS


def get(db: Session, key: str, *, legal_entity_id=None, branch_id=None, register_id=None):
    """The value at the most specific level that has one. The session supplies the tenant."""
    chain = []
    for level, id in (("register", register_id), ("branch", branch_id), ("legal_entity", legal_entity_id)):
        if id:
            chain = scopes.chain(db, level, UUID(str(id)))
            break
    values = {(v.scope_type, v.scope_id): v.value
              for v in db.scalars(select(SettingValue).where(SettingValue.key == key))}
    for link in [*chain, ("tenant", None)]:
        if link in values:
            return values[link]
    return DEFINITIONS[key].default


def put(db: Session, ctx: Ctx, key: str, value, scope_type: str, scope_id: UUID | None):
    definition = DEFINITIONS.get(key)
    if definition is None:
        raise not_found()
    if scope_type not in definition.scopes or (scope_type == "tenant") != (scope_id is None):
        raise AppError(422, "validation_error", "This setting cannot be changed at that level")
    scope = None
    if scope_id:
        if not scopes.chain(db, scope_type, scope_id):
            raise not_found()
        scope = access.Scope(scope_type, scope_id)
    access.require(db, ctx, definition.permission, scope)
    try:
        value = definition.adapter.validate_python(value, strict=True)
    except ValidationError as e:
        raise AppError(422, "validation_error", "Invalid value", {"problems": [x["msg"] for x in e.errors()]})
    if definition.check:
        definition.check(db, ctx, value)
    row = db.scalar(select(SettingValue).where(
        SettingValue.key == key, SettingValue.scope_type == scope_type,
        SettingValue.scope_id.is_not_distinct_from(scope_id)))
    before = {"value": row.value} if row else None
    if row is None:
        row = SettingValue(tenant_id=ctx.tenant_id, key=key, scope_type=scope_type, scope_id=scope_id)
        db.add(row)
    row.value = value
    db.flush()
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action="setting.update",
                 entity_type="setting", entity_id=row.id, before=before,
                 after={"key": key, "value": value, "scope_type": scope_type, "scope_id": scope_id}, ip=ctx.ip)
    return value
