from fastapi import APIRouter, Depends

from app.auth.deps import CurrentCtx, Db
from app.core.errors import AppError
from app.modules import service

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
