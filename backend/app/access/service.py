from datetime import datetime
from typing import NamedTuple
from uuid import UUID

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.access import catalog
from app.access.models import Role, RoleAssignment
from app.audit import service as audit
from app.core.context import Ctx
from app.core.errors import AppError, not_found
from app.core.model import now
from app.org import scopes
from app.users.models import User


class Scope(NamedTuple):
    type: str
    id: UUID


def permissions_of(role: Role) -> set[str]:
    return catalog.template_permissions(role.name) if role.is_template else set(role.permissions)


def grants(db: Session, user_id: UUID) -> list[tuple[RoleAssignment, Role]]:
    """Unexpired assignments of a user."""
    rows = db.execute(
        select(RoleAssignment, Role).join(Role, Role.id == RoleAssignment.role_id).where(
            RoleAssignment.user_id == user_id,
            or_(RoleAssignment.expires_at.is_(None), RoleAssignment.expires_at > now()),
        ))
    return [(a, r) for a, r in rows]


def _scopes_holding(db: Session, user_id: UUID, permission: str) -> set[tuple[str, UUID | None]]:
    return {(a.scope_type, a.scope_id) for a, r in grants(db, user_id) if permission in permissions_of(r)}


def can(db: Session, ctx: Ctx, permission: str, scope: Scope | None = None) -> bool:
    """Without a scope, asks for the permission across the whole tenant."""
    held = _scopes_holding(db, ctx.user_id, permission)
    if ("tenant", None) in held:
        return True
    return scope is not None and any(link in held for link in scopes.chain(db, scope.type, scope.id))


def require(db: Session, ctx: Ctx, permission: str, scope: Scope | None = None) -> None:
    if not can(db, ctx, permission, scope):
        raise AppError(403, "forbidden", "You do not have permission to do this")


def allowed_ids(db: Session, ctx: Ctx, permission: str, scope_type: str) -> set[UUID] | None:
    """Ids the user may act on at that level; None means all of them."""
    held = _scopes_holding(db, ctx.user_id, permission)
    if ("tenant", None) in held:
        return None
    return scopes.expand(db, held, scope_type)


def seed_templates(db: Session, tenant_id: UUID) -> None:
    db.add_all(Role(tenant_id=tenant_id, name=n, is_template=True) for n in catalog.TEMPLATE_NAMES)
    db.flush()


def role_by_name(db: Session, name: str) -> Role:
    return db.scalars(select(Role).where(Role.name == name)).one()


def assign(db: Session, tenant_id: UUID, user_id: UUID, role_id: UUID, scope_type: str = "tenant",
           scope_id: UUID | None = None, expires_at: datetime | None = None) -> None:
    db.add(RoleAssignment(tenant_id=tenant_id, user_id=user_id, role_id=role_id, scope_type=scope_type,
                          scope_id=scope_id, expires_at=expires_at))


def ensure_an_owner_remains(db: Session) -> None:
    """Call after a change, inside its transaction. Locking the role serialises concurrent removals."""
    owner = db.scalars(select(Role).where(Role.name == "Owner", Role.is_template).with_for_update()).one()
    active = db.scalar(
        select(RoleAssignment.id).join(User, User.id == RoleAssignment.user_id).where(
            RoleAssignment.role_id == owner.id, RoleAssignment.scope_type == "tenant",
            RoleAssignment.expires_at.is_(None), User.status == "active").limit(1))
    if active is None:
        raise AppError(409, "last_owner", "The business needs at least one active owner")


def _require_grantable(db: Session, ctx: Ctx, permissions: set[str], scope: Scope | None) -> None:
    if not all(can(db, ctx, p, scope) for p in permissions):
        raise AppError(403, "cannot_grant", "You cannot grant permissions or a scope you do not hold")


def save_role(db: Session, ctx: Ctx, name: str, permissions: list[str], role_id: UUID | None = None) -> Role:
    require(db, ctx, "roles.edit" if role_id else "roles.create")
    unknown = set(permissions) - catalog.all_permissions()
    if unknown:
        raise AppError(422, "validation_error", "Unknown permissions", {"permissions": sorted(unknown)})
    before = None
    if role_id:
        role = db.get(Role, role_id)
        if role is None:
            raise not_found()
        if role.is_template:
            raise AppError(409, "template_role", "Built-in roles cannot be edited. Create a custom role instead.")
        before = {"name": role.name, "permissions": list(role.permissions)}
        _require_grantable(db, ctx, set(role.permissions), None)
    _require_grantable(db, ctx, set(permissions), None)
    if db.scalar(select(Role.id).where(Role.name == name, Role.id != (role_id or UUID(int=0)))):
        raise AppError(409, "name_taken", "A role with this name already exists")
    if not role_id:
        role = Role(tenant_id=ctx.tenant_id, name=name)
        db.add(role)
    role.name, role.permissions = name, sorted(set(permissions))
    db.flush()
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id,
                 action="role.update" if role_id else "role.create", entity_type="role", entity_id=role.id,
                 before=before, after={"name": name, "permissions": role.permissions}, ip=ctx.ip)
    return role


def set_assignments(db: Session, ctx: Ctx, user_id: UUID, wanted: list) -> None:
    """Replace a user's assignments. The caller must be able to grant what is added and what is removed."""
    if db.get(User, user_id) is None:
        raise not_found()

    def key(a):
        return (a.role_id, a.scope_type, a.scope_id, a.expires_at)

    current = db.scalars(select(RoleAssignment).where(RoleAssignment.user_id == user_id)).all()
    before, after = {key(a) for a in current}, {key(a) for a in wanted}
    for role_id, scope_type, scope_id, _ in before ^ after:
        role = db.get(Role, role_id)
        if role is None:
            raise not_found()
        scope = None
        if scope_type != "tenant":
            if not scopes.chain(db, scope_type, scope_id):
                raise not_found()
            scope = Scope(scope_type, scope_id)
        require(db, ctx, "users.administer", scope)
        _require_grantable(db, ctx, permissions_of(role), scope)
    db.execute(delete(RoleAssignment).where(RoleAssignment.user_id == user_id))
    for a in wanted:
        assign(db, ctx.tenant_id, user_id, a.role_id, a.scope_type, a.scope_id, a.expires_at)
    db.flush()
    ensure_an_owner_remains(db)

    def describe(keys):
        return [{"role_id": r, "scope_type": t, "scope_id": s, "expires_at": e} for r, t, s, e in keys]

    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action="user.assignments",
                 entity_type="user", entity_id=user_id, before={"assignments": describe(before)},
                 after={"assignments": describe(after)}, ip=ctx.ip)


def add_assignment(db: Session, ctx: Ctx, user_id: UUID, role_id: UUID, scope_type: str,
                   scope_id: UUID | None, expires_at: datetime) -> None:
    """Add one time-limited assignment, with the same checks as set_assignments."""
    role = db.get(Role, role_id)
    if role is None or db.get(User, user_id) is None:
        raise not_found()
    scope = None
    if scope_type != "tenant":
        if not scopes.chain(db, scope_type, scope_id):
            raise not_found()
        scope = Scope(scope_type, scope_id)
    require(db, ctx, "users.administer", scope)
    _require_grantable(db, ctx, permissions_of(role), scope)
    assign(db, ctx.tenant_id, user_id, role_id, scope_type, scope_id, expires_at)


def effective(db: Session, user_id: UUID) -> list[dict]:
    return sorted((
        {"permission": p, "scope_type": a.scope_type, "scope_id": a.scope_id, "via_role": r.name,
         "expires_at": a.expires_at}
        for a, r in grants(db, user_id) for p in permissions_of(r)
    ), key=lambda row: (row["permission"], row["scope_type"], row["via_role"]))
