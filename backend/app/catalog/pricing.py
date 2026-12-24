from datetime import datetime
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import AwareDatetime, BaseModel, Field, model_validator
from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.access import service as access
from app.audit.models import AuditEvent
from app.auth.deps import CurrentCtx, Db
from app.auth.schemas import Name
from app.catalog import service
from app.catalog.models import PriceEntry, PriceList, Product
from app.core.errors import AppError, not_found
from app.core.model import now
from app.core.types import Money, Quantity
from app.org.models import Branch
from app.org.router import serialise

router = APIRouter(tags=["pricing"])


class PriceListIn(BaseModel):
    name: Name
    branch_id: UUID | None = None
    customer_group: Name | None = None
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def ordered(self):
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            raise ValueError("The end must be after the start")
        return self


class Price(BaseModel):
    product_id: UUID
    price: Money
    min_quantity: Quantity = Decimal(1)


def price_for(db: Session, product: Product, *, branch_id: UUID | None = None, customer_group: str | None = None,
              quantity: Decimal = Decimal(1), at: datetime | None = None) -> Decimal:
    """Customer group beats branch beats general; then the latest start, then the biggest quantity break."""
    at = at or now()
    rows = db.execute(
        select(PriceList, PriceEntry).join(PriceEntry, PriceEntry.list_id == PriceList.id).where(
            PriceEntry.product_id == product.id, PriceEntry.min_quantity <= quantity,
            or_(PriceList.starts_at.is_(None), PriceList.starts_at <= at),
            or_(PriceList.ends_at.is_(None), PriceList.ends_at > at),
            or_(PriceList.branch_id.is_(None), PriceList.branch_id == branch_id),
            or_(PriceList.customer_group.is_(None), PriceList.customer_group == customer_group),
        )).all()
    if not rows:
        return product.price

    def rank(row):
        price_list, entry = row
        specificity = 2 * (price_list.customer_group is not None) + (price_list.branch_id is not None)
        started = price_list.starts_at.timestamp() if price_list.starts_at else 0
        return specificity, started, price_list.id, entry.min_quantity

    return max(rows, key=rank)[1].price


@router.get("/price-lists")
def price_lists(ctx: CurrentCtx, db: Db):
    service.require_view(db, ctx)
    entries: dict = {}
    for e in db.scalars(select(PriceEntry).order_by(PriceEntry.id)):
        entries.setdefault(e.list_id, []).append(
            {"product_id": e.product_id, "price": str(e.price), "min_quantity": str(e.min_quantity)})
    return [{**serialise(p), "prices": entries.get(p.id, [])}
            for p in db.scalars(select(PriceList).order_by(PriceList.name))]


@router.post("/price-lists", status_code=201)
def create_list(data: PriceListIn, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "products.edit")
    if data.branch_id and db.get(Branch, data.branch_id) is None:
        raise not_found()
    if db.scalar(select(PriceList.id).where(PriceList.name == data.name)):
        raise AppError(409, "name_taken", "That name is already used")
    row = PriceList(tenant_id=ctx.tenant_id, **data.model_dump())
    db.add(row)
    db.flush()
    service.record(db, ctx, "create", row.id, after=data.model_dump(), entity="price_list")
    return serialise(row)


@router.put("/price-lists/{id}/prices")
def set_prices(id: UUID, prices: list[Price], ctx: CurrentCtx, db: Db):
    """Replace the list's prices and note each changed product in its history."""
    access.require(db, ctx, "products.edit")
    price_list = db.get(PriceList, id, with_for_update=True)
    if price_list is None:
        raise not_found()
    if len({(p.product_id, p.min_quantity) for p in prices}) != len(prices):
        raise AppError(422, "validation_error", "A quantity is listed twice for one product")
    for p in prices:
        product = service.get(db, p.product_id)
        low, high = product.min_price, product.max_price
        if (low is not None and p.price < low) or (high is not None and p.price > high):
            raise AppError(422, "validation_error", f"{product.name}: price is outside its permitted range")

    def by_product(rows):
        out: dict = {}
        for product_id, quantity, price in rows:
            out.setdefault(product_id, set()).add((quantity, price))
        return out

    old = by_product((e.product_id, e.min_quantity, e.price)
                     for e in db.scalars(select(PriceEntry).where(PriceEntry.list_id == id)))
    new = by_product((p.product_id, p.min_quantity, p.price) for p in prices)
    db.execute(delete(PriceEntry).where(PriceEntry.list_id == id))
    db.add_all(PriceEntry(tenant_id=ctx.tenant_id, list_id=id, **p.model_dump()) for p in prices)
    for product_id in old.keys() | new.keys():
        if old.get(product_id) != new.get(product_id):
            lowest = f"{min(new[product_id])[1]:.4f}" if product_id in new else None
            service.record(db, ctx, "price_list", product_id,
                           after={"price_list": price_list.name, "price": lowest})
    service.record(db, ctx, "set_prices", id, after={"count": len(prices)}, entity="price_list")
    return {"ok": True}


@router.get("/products/{id}/price")
def price(id: UUID, ctx: CurrentCtx, db: Db, branch_id: UUID | None = None, customer_group: str | None = None,
          quantity: Decimal = Query(Decimal(1), gt=0), at: AwareDatetime | None = None):
    service.require_view(db, ctx)
    found = price_for(db, service.get(db, id), branch_id=branch_id, customer_group=customer_group,
                      quantity=quantity, at=at)
    return {"price": str(found)}


@router.get("/products/{id}/price-history")
def history(id: UUID, ctx: CurrentCtx, db: Db):
    service.require_view(db, ctx)
    service.get(db, id)
    events = db.scalars(select(AuditEvent).where(AuditEvent.entity_type == "product", AuditEvent.entity_id == id)
                        .order_by(AuditEvent.id.desc()))
    out = []
    for e in events:
        after, before = e.after or {}, e.before or {}
        if e.action == "product.price_list":
            out.append({"at": e.created_at, "source": after["price_list"], "price": after["price"]})
        elif "price" in after and after["price"] != before.get("price"):
            out.append({"at": e.created_at, "source": "Base price", "price": f"{Decimal(after['price']):.4f}"})
    return out
