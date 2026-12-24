from uuid import UUID

from fastapi import APIRouter, Query, Response
from sqlalchemy import select

from app.access import service as access
from app.auth.deps import CurrentCtx, Db
from app.catalog import schemas, service
from app.catalog.models import Brand, Category, Unit
from app.core.errors import not_found
from app.org.router import serialise
from app.providers import storage

router = APIRouter(tags=["catalog"])


def _one(db, ctx, product):
    return service.describe(db, [product], service.sees_cost(db, ctx))[0]


def _named(path: str, entity: str, model, body):
    def listing(ctx: CurrentCtx, db: Db):
        service.require_view(db, ctx)
        return [serialise(r) for r in db.scalars(select(model).order_by(model.name))]

    def create(data: body, ctx: CurrentCtx, db: Db):
        return serialise(service.add_named(db, ctx, model, entity, data.model_dump()))

    router.add_api_route(f"/{path}", listing, methods=["GET"], name=f"list_{path}")
    router.add_api_route(f"/{path}", create, methods=["POST"], status_code=201, name=f"create_{entity}")


_named("categories", "category", Category, schemas.CategoryIn)
_named("brands", "brand", Brand, schemas.Named)
_named("units", "unit", Unit, schemas.UnitIn)


@router.get("/products")
def products(ctx: CurrentCtx, db: Db, search: str = Query("", max_length=100), category_id: UUID | None = None,
             archived: bool = False, limit: int = Query(500, ge=1, le=1000), offset: int = Query(0, ge=0)):
    service.require_view(db, ctx)
    rows = service.search(db, search.strip(), category_id, archived, limit, offset)
    return service.describe(db, rows, service.sees_cost(db, ctx))


@router.post("/products", status_code=201)
def create(data: schemas.ProductIn, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "products.create")
    if data.cost is not None and not service.sees_cost(db, ctx):
        raise service.forbidden()
    return _one(db, ctx, service.save(db, ctx, data))


@router.get("/products/{id}")
def one(id: UUID, ctx: CurrentCtx, db: Db):
    service.require_view(db, ctx)
    return _one(db, ctx, service.get(db, id))


@router.patch("/products/{id}")
def update(id: UUID, changes: dict, ctx: CurrentCtx, db: Db):
    return _one(db, ctx, service.patch(db, ctx, id, changes))


@router.post("/products/{id}/archive")
def archive(id: UUID, ctx: CurrentCtx, db: Db):
    service.set_archived(db, ctx, id, True)
    return {"ok": True}


@router.post("/products/{id}/restore")
def restore(id: UUID, ctx: CurrentCtx, db: Db):
    service.set_archived(db, ctx, id, False)
    return {"ok": True}


@router.put("/products/{id}/image")
def put_image(id: UUID, data: schemas.Image, ctx: CurrentCtx, db: Db):
    service.set_image(db, ctx, id, data.data_url)
    return {"ok": True}


@router.get("/products/{id}/image")
def get_image(id: UUID, ctx: CurrentCtx, db: Db):
    service.require_view(db, ctx)
    product = service.get(db, id)
    data = storage.get(f"{ctx.tenant_id}/products/{product.id}") if product.image_type else None
    if data is None:
        raise not_found()
    return Response(data, media_type=product.image_type, headers={"X-Content-Type-Options": "nosniff"})
