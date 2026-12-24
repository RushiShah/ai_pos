from datetime import date
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.access import service as access
from app.auth.deps import CurrentCtx, Db
from app.auth.schemas import Name
from app.core.errors import AppError
from app.core.types import Rate
from app.tax import service

router = APIRouter(tags=["tax"])


class Component(BaseModel):
    name: Name
    rate: Rate
    compound: bool = False


class Rates(BaseModel):
    effective_from: date
    components: list[Component] = Field(max_length=10)

    def stored(self) -> list[dict]:
        return [{"name": c.name, "rate": str(c.rate), "compound": c.compound} for c in self.components]


class Category(Rates):
    name: Name


@router.get("/tax-categories")
def categories(ctx: CurrentCtx, db: Db):
    if access.allowed_ids(db, ctx, "taxes.view", "branch") == set():
        raise AppError(403, "forbidden", "You do not have permission to do this")
    return service.listing(db)


@router.post("/tax-categories", status_code=201)
def create(data: Category, ctx: CurrentCtx, db: Db):
    return {"id": service.create(db, ctx, data.name, data.effective_from, data.stored()).id}


@router.post("/tax-categories/{id}/rates", status_code=201)
def add_rates(id: UUID, data: Rates, ctx: CurrentCtx, db: Db):
    service.add_rates(db, ctx, id, data.effective_from, data.stored())
    return {"ok": True}
