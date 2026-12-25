from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.access import service as access
from app.auth.deps import CurrentCtx, Db
from app.auth.schemas import Name
from app.core.errors import AppError, not_found
from app.modules import common
from app.orders import service
from app.orders.models import Channel, Order

router = APIRouter(tags=["online orders"])


class ChannelIn(BaseModel):
    name: Name
    kind: str = Field(pattern="^(online|marketplace|phone)$")
    price_group: str | None = Field(None, max_length=50)


class Status(BaseModel):
    status: str = Field(pattern="^(picking|ready|collected|shipped|delivered|cancelled)$")
    carrier: str = Field("", max_length=100)
    tracking: str = Field("", max_length=100)
    reason: str = Field("", max_length=200)


def _channel(c: Channel) -> dict:
    return {"id": c.id, "name": c.name, "kind": c.kind, "price_group": c.price_group, "active": c.active}


@router.get("/channels")
def channels(ctx: CurrentCtx, db: Db):
    if access.allowed_ids(db, ctx, "sales.view", "branch") == set():
        raise AppError(403, "forbidden", "You do not have permission to do this")
    return [_channel(c) for c in db.scalars(select(Channel).order_by(Channel.name))]


@router.post("/channels", status_code=201)
def add_channel(data: ChannelIn, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "settings.edit")
    row = Channel(tenant_id=ctx.tenant_id, name=data.name, kind=data.kind, price_group=data.price_group or None)
    db.add(row)
    db.flush()
    common.record(db, ctx, "channel.create", "sales_channel", row.id, name=row.name)
    return _channel(row)


@router.post("/channels/{id}/toggle")
def toggle_channel(id: UUID, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "settings.edit")
    row = db.get(Channel, id)
    if row is None:
        raise not_found()
    row.active = not row.active
    common.record(db, ctx, "channel.toggle", "sales_channel", id, active=row.active)
    return _channel(row)


@router.get("/orders")
def orders(ctx: CurrentCtx, db: Db, status: str = "", channel_id: UUID | None = None):
    allowed = access.allowed_ids(db, ctx, "sales.view", "branch")
    if allowed == set():
        raise AppError(403, "forbidden", "You do not have permission to do this")
    query = select(Order).order_by(Order.created_at.desc()).limit(500)
    if allowed is not None:
        query = query.where(Order.branch_id.in_(allowed))
    if status:
        query = query.where(Order.status == status)
    if channel_id:
        query = query.where(Order.channel_id == channel_id)
    return [service.show(db, o) for o in db.scalars(query)]


@router.post("/orders", status_code=201)
def place(data: service.OrderIn, ctx: CurrentCtx, db: Db):
    """An order taken by phone or keyed in from a channel with no connection of its own."""
    access.require(db, ctx, "sales.create")
    return service.show(db, service.create(db, ctx.tenant_id, ctx.user_id, data))


def _get(db, ctx, id: UUID, permission: str) -> Order:
    order = db.get(Order, id, with_for_update=True)
    if order is None:
        raise not_found()
    common.branch(db, ctx, order.branch_id, permission)
    return order


@router.get("/orders/{id}")
def one(id: UUID, ctx: CurrentCtx, db: Db):
    return service.show(db, _get(db, ctx, id, "sales.view"))


@router.post("/orders/{id}/status")
def set_status(id: UUID, data: Status, ctx: CurrentCtx, db: Db):
    order = _get(db, ctx, id, "sales.create")
    if data.status == "cancelled":
        access.require(db, ctx, "sales.refund", access.Scope("branch", order.branch_id))
    service.move(db, ctx.tenant_id, ctx.user_id, order, data.status, carrier=data.carrier, tracking=data.tracking,
                 reason=data.reason)
    return service.show(db, order)
