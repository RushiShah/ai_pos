from fastapi import APIRouter, Depends
from sqlalchemy import select

from app.access import service as access
from app.auth.deps import CurrentCtx, Db
from app.core.errors import AppError
from app.modules import service
from app.users.models import User

router = APIRouter(tags=["modules"])


def requires_module(key: str):
    """Route dependency for features that belong to an optional module."""
    def check(db: Db):
        if key not in service.active_keys(db):
            raise AppError(403, "module_inactive", "This feature is not turned on for your business")

    return Depends(check)


@router.get("/modules")
def modules(ctx: CurrentCtx, db: Db):
    return service.listing(db)


@router.post("/modules/{key}/activate")
def activate(key: str, ctx: CurrentCtx, db: Db):
    service.set_active(db, ctx, key, True)
    return {"ok": True}


@router.post("/modules/{key}/deactivate")
def deactivate(key: str, ctx: CurrentCtx, db: Db):
    service.set_active(db, ctx, key, False)
    return {"ok": True}


@router.get("/module-staff")
def staff(ctx: CurrentCtx, db: Db):
    """Who can be booked or given a job. Names only, for people who serve customers."""
    if access.allowed_ids(db, ctx, "sales.view", "branch") == set():
        raise AppError(403, "forbidden", "You do not have permission to do this")
    return [{"id": u.id, "name": u.name} for u in db.scalars(
        select(User).where(User.status == "active").order_by(User.name))]
