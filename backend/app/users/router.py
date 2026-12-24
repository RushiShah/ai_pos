from uuid import UUID

from fastapi import APIRouter, BackgroundTasks

from app.access import service as access
from app.auth.deps import CurrentCtx, Db
from app.auth.recovery import WEB_URL
from app.core.errors import AppError
from app.providers import registry
from app.users import schemas, service
from app.users.models import User

router = APIRouter(tags=["users"])


def _out(user: User) -> schemas.UserOut:
    return schemas.UserOut.model_validate(user, from_attributes=True)


@router.get("/users")
def list_users(ctx: CurrentCtx, db: Db) -> list[schemas.UserOut]:
    if access.allowed_ids(db, ctx, "users.view", "branch") == set():
        raise AppError(403, "forbidden", "You do not have permission to do this")
    return [_out(u) for u in db.scalars(service.visible(db, ctx).order_by(User.name, User.id))]


@router.post("/users/invite", status_code=201)
def invite(data: schemas.Invite, ctx: CurrentCtx, db: Db, tasks: BackgroundTasks) -> schemas.UserOut:
    user, token = service.invite(db, ctx, data)
    tasks.add_task(registry.email().send, user.email, "You have been invited",
                   f"Choose your password: {WEB_URL}/accept-invite?token={token}")
    return _out(user)


@router.post("/users/{user_id}/deactivate")
def deactivate(user_id: UUID, ctx: CurrentCtx, db: Db) -> schemas.UserOut:
    return _out(service.set_active(db, ctx, user_id, False))


@router.post("/users/{user_id}/activate")
def activate(user_id: UUID, ctx: CurrentCtx, db: Db) -> schemas.UserOut:
    return _out(service.set_active(db, ctx, user_id, True))
