from datetime import time
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import AwareDatetime, BaseModel, Field, ValidationError, model_validator
from sqlalchemy import func, select

from app.audit import service as audit
from app.auth.deps import CurrentCtx, Db
from app.auth.schemas import Name
from app.core.errors import AppError, not_found
from app.core.types import Money
from app.customers.router import require
from app.payments import service as payments
from app.promotions import service
from app.promotions.models import Promotion, PromotionUse

router = APIRouter(tags=["promotions"])

Clock = Annotated[str, Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]
COLUMNS = ("name", "code", "active", "usage_limit", "per_customer_limit")


class PromotionIn(BaseModel):
    name: Name
    kind: Literal["percent", "amount", "buy_get", "bundle"]
    value: Money = Field(description="Percent off, amount off, percent off the free units, or the bundle price")
    apply_to: Literal["line", "order"] = "line"
    priority: int = Field(100, ge=0, le=10000)
    stackable: bool = True
    product_ids: list[UUID] = Field([], max_length=500)
    category_ids: list[UUID] = Field([], max_length=100)
    customer_groups: list[str] = Field([], max_length=50)
    branch_ids: list[UUID] = Field([], max_length=200)
    channels: list[Literal["in_store", "self_checkout", "online", "delivery", "phone", "other"]] = []
    weekdays: list[Annotated[int, Field(ge=0, le=6)]] = []
    time_from: Clock | None = None
    time_to: Clock | None = None
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    min_quantity: Money = Decimal(0)
    min_total: Money = Decimal(0)
    buy: int = Field(0, ge=0, le=1000)
    get: int = Field(0, ge=0, le=1000)
    code: str | None = Field(None, min_length=2, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")
    usage_limit: int | None = Field(None, ge=1)
    per_customer_limit: int | None = Field(None, ge=1)
    active: bool = True

    @model_validator(mode="after")
    def sensible(self):
        if (self.kind in ("percent", "buy_get") and self.value > 100) or (self.kind != "bundle" and self.value <= 0):
            raise ValueError("Give a discount above zero, and no more than 100 percent")
        if self.kind == "buy_get" and not (self.buy and self.get):
            raise ValueError("Say how many to buy and how many are discounted")
        if self.kind == "bundle" and len(set(self.product_ids)) < 2:
            raise ValueError("A bundle needs at least two products")
        if self.time_from and self.time_to and self.time_from >= self.time_to:
            raise ValueError("The end time must be after the start time")
        return self


class PromotionPatch(BaseModel, extra="allow"):
    pass


def _columns(data: PromotionIn) -> dict:
    values = data.model_dump(mode="json")
    columns = {key: values.pop(key) for key in COLUMNS}
    columns["code"] = columns["code"] and columns["code"].upper()
    for key in ("value", "min_quantity", "min_total"):
        values[key] = str(values[key])
    return columns | {"rules": values}


def _check_code(db, code: str | None, keep: UUID | None = None) -> None:
    if code and db.scalar(select(Promotion.id).where(Promotion.code == code, Promotion.id != keep, Promotion.active)):
        raise AppError(409, "code_taken", "Another running offer uses that code")


def _state(db, p: Promotion, used: int, given) -> dict:
    return {**p.rules, **{key: getattr(p, key) for key in COLUMNS}, "id": p.id, "used": used,
            "given": payments.money(db, p.tenant_id, given)}


@router.get("/promotions")
def listing(ctx: CurrentCtx, db: Db):
    require(db, ctx, "promotions.view")
    totals = {id: (count, total) for id, count, total in db.execute(
        select(PromotionUse.promotion_id, func.count(), func.sum(PromotionUse.amount))
        .group_by(PromotionUse.promotion_id))}
    return [_state(db, p, *totals.get(p.id, (0, 0)))
            for p in db.scalars(select(Promotion).order_by(Promotion.active.desc(), Promotion.name).limit(500))]


@router.post("/promotions", status_code=201)
def create(data: PromotionIn, ctx: CurrentCtx, db: Db):
    require(db, ctx, "promotions.create")
    columns = _columns(data)
    _check_code(db, columns["code"])
    row = Promotion(tenant_id=ctx.tenant_id, **columns)
    db.add(row)
    db.flush()
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action="promotion.create",
                 entity_type="promotion", entity_id=row.id, after=columns, ip=ctx.ip)
    return _state(db, row, 0, 0)


@router.patch("/promotions/{id}")
def update(id: UUID, patch: PromotionPatch, ctx: CurrentCtx, db: Db):
    require(db, ctx, "promotions.edit")
    row = db.get(Promotion, id, with_for_update=True)
    if row is None:
        raise not_found()
    current = {**row.rules, **{key: getattr(row, key) for key in COLUMNS}}
    try:
        data = PromotionIn.model_validate(current | patch.model_dump())
    except ValidationError as error:
        raise AppError(422, "validation_error", error.errors()[0]["msg"]) from None
    columns = _columns(data)
    if columns["active"]:
        _check_code(db, columns["code"], row.id)
    for key, value in columns.items():
        setattr(row, key, value)
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action="promotion.edit",
                 entity_type="promotion", entity_id=row.id, before=current, after=columns, ip=ctx.ip)
    return _state(db, row, service.uses(db).get(row.id, 0), 0)
