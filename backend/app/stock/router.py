from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.access import service as access
from app.auth.deps import CurrentCtx, Db
from app.auth.schemas import Name
from app.catalog.models import Product
from app.core.errors import AppError, not_found
from app.core.types import Money
from app.settings_ import service as settings
from app.stock import service
from app.stock.models import StockMovement

router = APIRouter(tags=["stock"])


class Movement(BaseModel):
    product_id: UUID
    warehouse_id: UUID
    kind: Literal["receive", "adjust", "damage", "write_off"]
    quantity: Decimal = Field(max_digits=12, decimal_places=3)
    reason: Name
    unit_cost: Money | None = None
    batch: str | None = Field(None, max_length=100)
    expiry: date | None = None
    serials: list[Annotated[str, Field(min_length=1, max_length=100)]] | None = Field(None, max_length=500)


def _visible(db, ctx, query, warehouse_id: UUID | None):
    allowed = access.allowed_ids(db, ctx, "inventory.view", "warehouse")
    if allowed is not None:
        if not allowed:
            raise AppError(403, "forbidden", "You do not have permission to do this")
        query = query.where(StockMovement.warehouse_id.in_(allowed))
    if warehouse_id:
        query = query.where(StockMovement.warehouse_id == warehouse_id)
    return query


@router.post("/stock/movements", status_code=201)
def create(data: Movement, ctx: CurrentCtx, db: Db):
    scope = access.Scope("warehouse", data.warehouse_id)
    if not access.can(db, ctx, "inventory.create", scope):
        seen = access.allowed_ids(db, ctx, "inventory.view", "warehouse")
        if seen and data.warehouse_id not in seen:
            raise not_found()
        access.require(db, ctx, "inventory.create", scope)
    row = service.record(db, ctx.tenant_id, ctx.user_id, data.product_id, data.warehouse_id, data.kind,
                         data.quantity, data.reason, allow_negative=settings.get(db, "inventory.allow_negative"),
                         unit_cost=data.unit_cost, batch=data.batch, expiry=data.expiry, serials=data.serials)
    return {"id": row.id}


@router.get("/stock/balances")
def balances(ctx: CurrentCtx, db: Db, warehouse_id: UUID | None = None):
    query = select(StockMovement.product_id, StockMovement.warehouse_id, Product.name, Product.sku,
                   func.sum(StockMovement.quantity)).join(Product, Product.id == StockMovement.product_id)
    query = _visible(db, ctx, query, warehouse_id).group_by(
        StockMovement.product_id, StockMovement.warehouse_id, Product.name, Product.sku).order_by(Product.name)
    return [{"product_id": p, "warehouse_id": w, "name": name, "sku": sku, "quantity": f"{total:.3f}"}
            for p, w, name, sku, total in db.execute(query)]


@router.get("/stock/movements")
def movements(ctx: CurrentCtx, db: Db, warehouse_id: UUID | None = None, product_id: UUID | None = None,
              limit: int = Query(200, ge=1, le=500)):
    query = select(StockMovement, Product.name).join(Product, Product.id == StockMovement.product_id)
    if product_id:
        query = query.where(StockMovement.product_id == product_id)
    query = _visible(db, ctx, query, warehouse_id).order_by(StockMovement.id.desc()).limit(limit)
    return [{"id": m.id, "at": m.created_at, "product_id": m.product_id, "name": name,
             "warehouse_id": m.warehouse_id, "kind": m.kind, "quantity": f"{m.quantity:.3f}", "reason": m.reason,
             "actor_id": m.actor_id} for m, name in db.execute(query)]


def _number(value: Decimal) -> str:
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return text or "0"


@router.get("/stock/availability")
def availability(product_id: UUID, warehouse_id: UUID, ctx: CurrentCtx, db: Db):
    if not access.can(db, ctx, "inventory.view", access.Scope("warehouse", warehouse_id)):
        raise AppError(403, "forbidden", "You do not have permission to do this")
    product = db.get(Product, product_id)
    if product is None:
        raise not_found()
    found = service.available(db, product, warehouse_id)
    return {"available": None if found is None else _number(found)}
