"""Rooms, bookings, check-in and check-out. A guest's folio becomes one bill the till collects."""
from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.access import service as access
from app.auth.deps import CurrentCtx, Db
from app.auth.schemas import Name
from app.catalog import pricing
from app.catalog.models import Product
from app.core.context import Ctx
from app.core.errors import not_found
from app.core.types import Quantity
from app.customers.models import Customer
from app.hotel.models import FolioCharge, Room, RoomType, Stay
from app.modules import billing, common
from app.modules.router import requires_module
from app.payments import service as payments
from app.sales.models import SalesDocument

router = APIRouter(prefix="/hotel", tags=["hospitality"], dependencies=[requires_module("hospitality")])

HOLDING = ("booked", "in_house")  # stays that take a room of their type


class RoomTypeIn(BaseModel):
    name: Name
    product_id: UUID
    sleeps: int = Field(ge=1, le=20)


class RoomIn(BaseModel):
    branch_id: UUID
    room_type_id: UUID
    number: str = Field(min_length=1, max_length=20)


class Housekeeping(BaseModel):
    state: Literal["clean", "dirty", "out_of_service"]


class StayIn(BaseModel):
    branch_id: UUID
    customer_id: UUID
    room_type_id: UUID
    arrives: date
    departs: date
    adults: int = Field(1, ge=1, le=20)


class CheckIn(BaseModel):
    room_id: UUID


class ChargeIn(BaseModel):
    product_id: UUID
    quantity: Quantity


class VoidIn(BaseModel):
    reason: str = Field(min_length=1, max_length=300)


def _one(db: Session, model, id: UUID, lock: bool = False):
    row = db.get(model, id, with_for_update=lock)
    if row is None:
        raise not_found()
    return row


def _anywhere(db: Session, ctx: Ctx, permission: str) -> None:
    if access.allowed_ids(db, ctx, permission, "branch") == set():
        access.require(db, ctx, permission)


def _type(t: RoomType) -> dict:
    return {"id": t.id, "name": t.name, "product_id": t.product_id, "sleeps": t.sleeps}


def _room(db: Session, r: Room) -> dict:
    return {"id": r.id, "number": r.number, "room_type_id": r.room_type_id,
            "room_type": db.get(RoomType, r.room_type_id).name, "housekeeping": r.housekeeping,
            "occupied": db.scalar(select(Stay.id).where(Stay.room_id == r.id, Stay.status == "in_house")) is not None}


def _free(db: Session, branch_id: UUID, room_type_id: UUID, arrives: date, departs: date) -> int:
    """Rooms of a type not yet promised for any night between the two dates."""
    rooms = db.scalar(select(func.count(Room.id)).where(
        Room.branch_id == branch_id, Room.room_type_id == room_type_id, Room.housekeeping != "out_of_service"))
    taken = db.execute(select(Stay.arrives, Stay.departs).where(
        Stay.branch_id == branch_id, Stay.room_type_id == room_type_id, Stay.status.in_(HOLDING),
        Stay.arrives < departs, Stay.departs > arrives)).all()
    # the fullest single night decides
    nights = [arrives.fromordinal(n) for n in range(arrives.toordinal(), departs.toordinal())]
    return rooms - max((sum(a <= night < d for a, d in taken) for night in nights), default=0)


def _lines(db: Session, stay: Stay) -> list[tuple]:
    night = db.get(Product, db.get(RoomType, stay.room_type_id).product_id)
    charges = db.scalars(select(FolioCharge).where(FolioCharge.stay_id == stay.id, FolioCharge.void_reason == "")
                         .order_by(FolioCharge.created_at))
    return [(night, Decimal((stay.departs - stay.arrives).days), stay.rate),
            *[(db.get(Product, c.product_id), c.quantity, c.unit_price) for c in charges]]


def _show(db: Session, stay: Stay) -> dict:
    money = lambda value: payments.money(db, stay.tenant_id, value)  # noqa: E731
    room = stay.room_id and db.get(Room, stay.room_id)
    bill = stay.document_id and db.get(SalesDocument, stay.document_id)
    charges = db.scalars(select(FolioCharge).where(FolioCharge.stay_id == stay.id).order_by(FolioCharge.created_at))
    return {
        "id": stay.id, "number": stay.number, "status": stay.status, "branch_id": stay.branch_id,
        "customer_id": stay.customer_id, "customer": db.get(Customer, stay.customer_id).name,
        "room_type_id": stay.room_type_id, "room_type": db.get(RoomType, stay.room_type_id).name,
        "room": room and room.number, "arrives": stay.arrives, "departs": stay.departs, "adults": stay.adults,
        "nights": (stay.departs - stay.arrives).days, "rate": money(stay.rate),
        "total": money(bill.total if bill else billing.total_of(db, stay.tenant_id, _lines(db, stay), stay.customer_id)),
        "charges": [{"id": c.id, "name": c.name, "quantity": billing.plain(c.quantity),
                     "unit_price": money(c.unit_price), "void_reason": c.void_reason} for c in charges],
        "payment": billing.state(db, stay.document_id), "bill": billing.summary(db, bill) if bill else None}


@router.get("/room-types")
def room_types(ctx: CurrentCtx, db: Db):
    _anywhere(db, ctx, "sales.view")
    return [_type(t) for t in db.scalars(select(RoomType).order_by(RoomType.name))]


@router.post("/room-types", status_code=201)
def add_room_type(data: RoomTypeIn, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "products.edit")
    _one(db, Product, data.product_id)
    row = RoomType(tenant_id=ctx.tenant_id, **data.model_dump())
    db.add(row)
    db.flush()
    common.record(db, ctx, "room_type.create", "room_type", row.id, name=row.name)
    return _type(row)


@router.get("/rooms")
def rooms(branch_id: UUID, ctx: CurrentCtx, db: Db):
    common.branch(db, ctx, branch_id, "sales.view")
    return [_room(db, r) for r in db.scalars(select(Room).where(Room.branch_id == branch_id).order_by(Room.number))]


@router.post("/rooms", status_code=201)
def add_room(data: RoomIn, ctx: CurrentCtx, db: Db):
    common.branch(db, ctx, data.branch_id, "branches.edit")
    _one(db, RoomType, data.room_type_id)
    row = Room(tenant_id=ctx.tenant_id, housekeeping="clean", **data.model_dump())
    db.add(row)
    db.flush()
    common.record(db, ctx, "room.create", "room", row.id, number=row.number)
    return _room(db, row)


@router.post("/rooms/{id}/housekeeping")
def housekeeping(id: UUID, data: Housekeeping, ctx: CurrentCtx, db: Db):
    row = _one(db, Room, id, lock=True)
    common.branch(db, ctx, row.branch_id, "sales.create")
    row.housekeeping = data.state
    common.record(db, ctx, "room.housekeeping", "room", id, state=data.state)
    return _room(db, row)


@router.get("/availability")
def availability(branch_id: UUID, arrives: date, departs: date, ctx: CurrentCtx, db: Db):
    common.branch(db, ctx, branch_id, "sales.view")
    if not 0 < (departs - arrives).days <= 366:
        raise common.invalid("Leaving must be after arriving, within a year")
    return [{**_type(t), "free": max(_free(db, branch_id, t.id, arrives, departs), 0),
             "rate": payments.money(db, ctx.tenant_id, pricing.price_for(db, db.get(Product, t.product_id),
                                                                          branch_id=branch_id))}
            for t in db.scalars(select(RoomType).order_by(RoomType.name))]


@router.post("/stays", status_code=201)
def book(data: StayIn, ctx: CurrentCtx, db: Db):
    common.branch(db, ctx, data.branch_id, "sales.create")
    guest = common.customer(db, data.customer_id)
    kind = _one(db, RoomType, data.room_type_id)
    if not 0 < (data.departs - data.arrives).days <= 366:
        raise common.invalid("Leaving must be after arriving, within a year")
    if data.adults > kind.sleeps:
        raise common.invalid(f"A {kind.name} sleeps {kind.sleeps}")
    common.lock(db, f"rooms:{ctx.tenant_id}")  # the last room is promised once
    if _free(db, data.branch_id, kind.id, data.arrives, data.departs) < 1:
        raise common.conflict(f"No {kind.name} is free for those nights")
    count = db.scalar(select(func.count(Stay.id)))
    night = db.get(Product, kind.product_id)
    row = Stay(tenant_id=ctx.tenant_id, number=f"ST-{count + 1:05d}", status="booked",
               rate=pricing.price_for(db, night, branch_id=data.branch_id),
               **data.model_dump(exclude={"customer_id"}), customer_id=guest.id)
    db.add(row)
    db.flush()
    common.record(db, ctx, "stay.book", "stay", row.id, number=row.number)
    return _show(db, row)


@router.get("/stays")
def stays(branch_id: UUID, ctx: CurrentCtx, db: Db):
    common.branch(db, ctx, branch_id, "sales.view")
    return [_show(db, s) for s in db.scalars(select(Stay).where(Stay.branch_id == branch_id)
                                             .order_by(Stay.arrives.desc(), Stay.number.desc()).limit(300))]


def _stay(db: Session, ctx: Ctx, id: UUID, permission: str = "sales.create") -> Stay:
    row = _one(db, Stay, id, lock=True)
    common.branch(db, ctx, row.branch_id, permission)
    return row


def _expect(stay: Stay, status: str) -> None:
    if stay.status != status:
        raise common.conflict(f"This booking is {stay.status.replace('_', ' ')}")


@router.get("/stays/{id}")
def stay(id: UUID, ctx: CurrentCtx, db: Db):
    return _show(db, _stay(db, ctx, id, "sales.view"))


@router.post("/stays/{id}/check-in")
def check_in(id: UUID, data: CheckIn, ctx: CurrentCtx, db: Db):
    row = _stay(db, ctx, id)
    _expect(row, "booked")
    room = _one(db, Room, data.room_id, lock=True)
    if room.branch_id != row.branch_id or room.room_type_id != row.room_type_id:
        raise common.invalid("Choose a room of the type that was booked")
    if room.housekeeping != "clean":
        raise common.conflict(f"Room {room.number} is not ready")
    if db.scalar(select(Stay.id).where(Stay.room_id == room.id, Stay.status == "in_house")):
        raise common.conflict(f"Someone is in room {room.number}")
    row.status, row.room_id = "in_house", room.id
    db.flush()
    common.record(db, ctx, "stay.check_in", "stay", id, room=room.number)
    return _show(db, row)


@router.post("/stays/{id}/charges")
def charge(id: UUID, data: ChargeIn, ctx: CurrentCtx, db: Db):
    row = _stay(db, ctx, id)
    _expect(row, "in_house")
    product = _one(db, Product, data.product_id)
    db.add(FolioCharge(tenant_id=ctx.tenant_id, stay_id=id, product_id=product.id, name=product.name,
                       quantity=data.quantity, added_by=ctx.user_id, void_reason="",
                       unit_price=pricing.price_for(db, product, branch_id=row.branch_id, quantity=data.quantity)))
    db.flush()
    common.record(db, ctx, "stay.charge", "stay", id, item=product.name, quantity=str(data.quantity))
    return _show(db, row)


@router.post("/stays/{id}/charges/{charge_id}/void")
def void_charge(id: UUID, charge_id: UUID, data: VoidIn, ctx: CurrentCtx, db: Db):
    row = _stay(db, ctx, id, "sales.void")
    _expect(row, "in_house")
    found = _one(db, FolioCharge, charge_id, lock=True)
    if found.stay_id != id:
        raise not_found()
    found.void_reason = data.reason
    db.flush()
    common.record(db, ctx, "stay.void_charge", "stay", id, item=found.name, reason=data.reason)
    return _show(db, row)


@router.post("/stays/{id}/check-out")
def check_out(id: UUID, ctx: CurrentCtx, db: Db):
    row = _stay(db, ctx, id)
    _expect(row, "in_house")
    bill = billing.raise_bill(db, ctx.tenant_id, ctx.user_id, row.branch_id, _lines(db, row),
                              customer_id=row.customer_id, note=f"Stay {row.number}")
    row.status, row.document_id = "checked_out", bill.id
    db.get(Room, row.room_id).housekeeping = "dirty"
    db.flush()
    common.record(db, ctx, "stay.check_out", "stay", id)
    return _show(db, row)


def _close(db: Session, ctx: Ctx, id: UUID, status: str) -> dict:
    row = _stay(db, ctx, id)
    _expect(row, "booked")
    if status == "no_show" and row.arrives > date.today():
        raise common.conflict("They are not due yet")
    row.status = status
    db.flush()
    common.record(db, ctx, f"stay.{status}", "stay", id)
    return _show(db, row)


@router.post("/stays/{id}/cancel")
def cancel(id: UUID, ctx: CurrentCtx, db: Db):
    return _close(db, ctx, id, "cancelled")


@router.post("/stays/{id}/no-show")
def no_show(id: UUID, ctx: CurrentCtx, db: Db):
    return _close(db, ctx, id, "no_show")
