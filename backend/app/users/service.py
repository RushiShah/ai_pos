from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.subscriptions import service as subscriptions
from app.access import service as access
from app.access.models import RoleAssignment
from app.audit import service as audit
from app.auth import service as auth
from app.auth import tokens
from app.auth.models import Identity
from app.core.context import Ctx
from app.core.errors import AppError, not_found
from app.core.ids import new_id
from app.users import schemas
from app.users.models import User

LEVELS = ("legal_entity", "branch", "warehouse", "register")


def visible(db: Session, ctx: Ctx):
    """Users with a role somewhere the caller may look."""
    query = select(User)
    allowed = access.allowed_ids(db, ctx, "users.view", "branch")
    if allowed is None:
        return query
    ids = set().union(*(access.allowed_ids(db, ctx, "users.view", level) for level in LEVELS))
    return query.where(User.id.in_(select(RoleAssignment.user_id).where(RoleAssignment.scope_id.in_(ids))))


def require_inspectable(db: Session, ctx: Ctx, user_id: UUID) -> None:
    """Yourself, or a user you can see."""
    if user_id == ctx.user_id:
        return
    if access.allowed_ids(db, ctx, "users.view", "branch") == set():
        raise AppError(403, "forbidden", "You do not have permission to do this")
    if db.scalar(visible(db, ctx).where(User.id == user_id)) is None:
        raise not_found()


def _manageable(db: Session, ctx: Ctx, user_id: UUID) -> User:
    """The user, if the caller administers every place that user has a role."""
    user = db.scalar(visible(db, ctx).where(User.id == user_id))
    if user is None:
        raise not_found()
    held = db.scalars(select(RoleAssignment).where(RoleAssignment.user_id == user_id)).all()
    for a in held or [None]:
        scope = access.Scope(a.scope_type, a.scope_id) if a and a.scope_id else None
        access.require(db, ctx, "users.administer", scope)
    return user


def invite(db: Session, ctx: Ctx, data: schemas.Invite) -> tuple[User, str]:
    taken = AppError(409, "email_taken", "An account with this email already exists")
    if db.scalar(select(Identity.user_id).where(Identity.email == data.email)):
        raise taken
    subscriptions.require_room(db, ctx.tenant_id, "users")
    user = User(id=new_id(), tenant_id=ctx.tenant_id, email=data.email, name=data.name, status="invited")
    db.add(user)
    db.add(Identity(user_id=user.id, tenant_id=ctx.tenant_id, email=data.email))
    db.flush()
    # checks that the caller may administer and grant every requested role
    access.set_assignments(db, ctx, user.id, data.assignments)
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action="user.invite", entity_type="user",
                 entity_id=user.id, after={"email": user.email, "name": user.name}, ip=ctx.ip)
    return user, tokens.issue(db, user.id, ctx.tenant_id, "invite")


def set_active(db: Session, ctx: Ctx, user_id: UUID, active: bool) -> User:
    user = _manageable(db, ctx, user_id)
    before = user.status
    if active:
        if before == "inactive":
            subscriptions.require_room(db, ctx.tenant_id, "users")
        identity = db.get(Identity, user_id)
        user.status = "active" if identity.password_hash else "invited"
    else:
        user.status = "inactive"
        db.flush()
        access.ensure_an_owner_remains(db)
        auth.revoke_sessions(db, user_id=user_id)
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id,
                 action="user.activate" if active else "user.deactivate", entity_type="user", entity_id=user_id,
                 before={"status": before}, after={"status": user.status}, ip=ctx.ip)
    return user
