"""Tables, open tickets, the kitchen screen and reservations. Money is taken at the till from the bill."""
from datetime import date, timedelta
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.access import service as access
from app.audit import service as audit
from app.auth.deps import CurrentCtx, Db
from app.auth.schemas import Name
from app.catalog import pricing
from app.catalog.models import Category, Product
from app.core.context import Ctx
from app.core.errors import AppError, not_found
from app.core.ids import new_id
from app.core.model import now
from app.core.types import Quantity
from app.hardware import service as hardware
from app.modules import billing
from app.modules.router import requires_module
from app.org.models import Branch
from app.payments import service as payments
from app.restaurant.models import DiningTable, ModifierGroup, Reservation, Station, Ticket, TicketItem
from app.sales.models import SalesDocument
from app.settings_ import registry, service as settings

registry.define("restaurant.service_charge_percent", Annotated[int, Field(ge=0, le=50)], 0, ["tenant", "branch"])

router = APIRouter(prefix="/restaurant", tags=["restaurant"], dependencies=[requires_module("restaurant")])

STEPS = ("sent", "preparing", "ready", "served")


def _branch(db: Session, ctx: Ctx, branch_id: UUID, permission: str) -> Branch:
    access.require(db, ctx, permission, access.Scope("branch", branch_id))
    branch = db.get(Branch, branch_id)
    if branch is None:
        raise not_found()
    return branch


def _taken(message: str) -> AppError:
    return AppError(409, "conflict", message)


def _invalid(message: str) -> AppError:
    return AppError(422, "validation_error", message)


def _lock(db: Session, key) -> None:
    db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(str(key), 0))))


def _audit(db, ctx: Ctx, action: str, entity: str, id: UUID, **after) -> None:
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action=action, entity_type=entity, entity_id=id,
                 after=after, ip=ctx.ip)


# --- setup ---

class TableIn(BaseModel):
    branch_id: UUID
    name: Name
    area: str = Field("", max_length=100)
    seats: int = Field(2, ge=1, le=100)


class GroupIn(BaseModel):
    name: Name
    min_select: int = Field(0, ge=0, le=20)
    max_select: int = Field(1, ge=1, le=20)
    option_ids: list[UUID] = Field(min_length=1, max_length=50)
    product_ids: list[UUID] = Field(min_length=1, max_length=500)


class StationIn(BaseModel):
    branch_id: UUID
    name: Name
    category_ids: list[UUID] = Field([], max_length=100)


def _table(t: DiningTable) -> dict:
    return {"id": t.id, "branch_id": t.branch_id, "name": t.name, "area": t.area, "seats": t.seats}


@router.get("/tables")
def tables(ctx: CurrentCtx, db: Db, branch_id: UUID | None = None):
    allowed = access.allowed_ids(db, ctx, "sales.view", "branch")
    query = select(DiningTable).where(~DiningTable.archived).order_by(DiningTable.area, DiningTable.name)
    if branch_id:
        query = query.where(DiningTable.branch_id == branch_id)
    return [_table(t) for t in db.scalars(query) if allowed is None or t.branch_id in allowed]


@router.post("/tables", status_code=201)
def add_table(data: TableIn, ctx: CurrentCtx, db: Db):
    _branch(db, ctx, data.branch_id, "settings.edit")
    row = DiningTable(tenant_id=ctx.tenant_id, **data.model_dump())
    db.add(row)
    db.flush()
    _audit(db, ctx, "table.create", "dining_table", row.id, name=row.name)
    return _table(row)


@router.post("/tables/{id}/archive")
def archive_table(id: UUID, ctx: CurrentCtx, db: Db):
    row = db.get(DiningTable, id)
    if row is None:
        raise not_found()
    _branch(db, ctx, row.branch_id, "settings.edit")
    row.archived = True
    _audit(db, ctx, "table.archive", "dining_table", id)
    return {"ok": True}


def _group(g: ModifierGroup) -> dict:
    return {"id": g.id, "name": g.name, "min_select": g.min_select, "max_select": g.max_select,
            "option_ids": g.option_ids, "product_ids": g.product_ids}


@router.get("/modifier-groups")
def groups(ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "settings.view")
    return [_group(g) for g in db.scalars(select(ModifierGroup).order_by(ModifierGroup.name))]


@router.post("/modifier-groups", status_code=201)
def add_group(data: GroupIn, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "settings.edit")
    if data.min_select > data.max_select:
        raise _invalid("The fewest choices cannot exceed the most")
    if any(db.get(Product, id) is None for id in {*data.option_ids, *data.product_ids}):
        raise not_found()
    row = ModifierGroup(tenant_id=ctx.tenant_id, **data.model_dump())
    db.add(row)
    db.flush()
    _audit(db, ctx, "modifier_group.create", "modifier_group", row.id, name=row.name)
    return _group(row)


@router.delete("/modifier-groups/{id}", status_code=204)
def drop_group(id: UUID, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "settings.edit")
    row = db.get(ModifierGroup, id)
    if row is None:
        raise not_found()
    db.delete(row)
    _audit(db, ctx, "modifier_group.delete", "modifier_group", id)


def _station(s: Station) -> dict:
    return {"id": s.id, "branch_id": s.branch_id, "name": s.name, "category_ids": s.category_ids}


@router.get("/stations")
def stations(ctx: CurrentCtx, db: Db, branch_id: UUID):
    _branch(db, ctx, branch_id, "kitchen.view")
    return [_station(s) for s in db.scalars(select(Station).where(Station.branch_id == branch_id)
                                            .order_by(Station.name))]


@router.post("/stations", status_code=201)
def add_station(data: StationIn, ctx: CurrentCtx, db: Db):
    _branch(db, ctx, data.branch_id, "settings.edit")
    if any(db.get(Category, id) is None for id in data.category_ids):
        raise not_found()
    row = Station(tenant_id=ctx.tenant_id, **data.model_dump())
    db.add(row)
    db.flush()
    _audit(db, ctx, "station.create", "kitchen_station", row.id, name=row.name)
    return _station(row)


@router.delete("/stations/{id}", status_code=204)
def drop_station(id: UUID, ctx: CurrentCtx, db: Db):
    row = db.get(Station, id)
    if row is None:
        raise not_found()
    _branch(db, ctx, row.branch_id, "settings.edit")
    db.delete(row)
    _audit(db, ctx, "station.delete", "kitchen_station", id)


# --- menu and floor ---

@router.get("/menu")
def menu(ctx: CurrentCtx, db: Db, branch_id: UUID):
    _branch(db, ctx, branch_id, "sales.create")
    groups = db.scalars(select(ModifierGroup).order_by(ModifierGroup.name)).all()
    options = {id for g in groups for id in g.option_ids}
    products = db.scalars(select(Product).where(Product.archived_at.is_(None), Product.parent_id.is_(None))
                          .order_by(Product.name)).all()
    by_id = {p.id: p for p in products}

    def price(p):
        return payments.money(db, ctx.tenant_id, pricing.price_for(db, p, branch_id=branch_id))

    return [{"id": p.id, "name": p.name, "price": price(p), "category_id": p.category_id,
             "groups": [{"name": g.name, "min_select": g.min_select, "max_select": g.max_select,
                         "options": [{"id": o, "name": by_id[o].name, "price": price(by_id[o])}
                                     for o in g.option_ids if o in by_id]}
                        for g in groups if p.id in g.product_ids]}
            for p in products if branch_id not in p.unavailable_branch_ids and p.id not in options
            and not (p.sku or "").startswith("FEE-")]


def _items(db: Session, ticket_id: UUID) -> list[TicketItem]:
    return db.scalars(select(TicketItem).where(TicketItem.ticket_id == ticket_id)
                      .order_by(TicketItem.created_at, TicketItem.id)).all()


def _status(db: Session, ticket: Ticket, items: list[TicketItem]) -> str:
    if ticket.cancelled:
        return "cancelled"
    states = {billing.state(db, i.document_id) for i in items if i.status != "void"}
    if not states or "" in states:
        return "open"
    return "paid" if states == {"paid"} else "billed"


def _ticket(db: Session, ticket: Ticket) -> dict:
    items = _items(db, ticket.id)
    table = ticket.table_id and db.get(DiningTable, ticket.table_id)
    live = [i for i in items if i.status != "void"]
    shown = []
    for item in items:
        if item.parent_item_id:
            continue
        family = [item, *(c for c in items if c.parent_item_id == item.id)]
        shown.append({"id": item.id, "name": item.name, "quantity": billing.plain(item.quantity),
                      "modifiers": item.modifiers, "note": item.note, "status": item.status, "reason": item.reason,
                      "billed": bool(billing.state(db, item.document_id)),
                      "amount": payments.money(db, ticket.tenant_id,
                                               sum((f.quantity * f.unit_price for f in family), Decimal(0)))})
    total = sum((i.quantity * i.unit_price for i in live), Decimal(0))
    return {"id": ticket.id, "number": ticket.number, "branch_id": ticket.branch_id, "order_type": ticket.order_type,
            "table_id": ticket.table_id, "table": table.name if table else None, "guests": ticket.guests,
            "customer_name": ticket.customer_name, "phone": ticket.phone, "simulated": ticket.simulated,
            "status": _status(db, ticket, items), "opened_at": ticket.created_at, "items": shown,
            "total": payments.money(db, ticket.tenant_id, total)}


def _get(db: Session, ctx: Ctx, id: UUID, permission: str = "sales.create", lock: bool = True) -> Ticket:
    if lock:
        _lock(db, f"ticket:{id}")
    ticket = db.get(Ticket, id)
    if ticket is None:
        raise not_found()
    _branch(db, ctx, ticket.branch_id, permission)
    return ticket


def _editable(db: Session, ticket: Ticket) -> Ticket:
    if _status(db, ticket, _items(db, ticket.id)) != "open":
        raise _taken("This ticket is closed")
    return ticket


def _occupant(db: Session, table_id: UUID) -> Ticket | None:
    for ticket in db.scalars(select(Ticket).where(Ticket.table_id == table_id, ~Ticket.cancelled)
                             .order_by(Ticket.created_at.desc()).limit(20)):
        if _status(db, ticket, _items(db, ticket.id)) == "open":
            return ticket
    return None


def _free_table(db: Session, branch_id: UUID, table_id: UUID) -> None:
    table = db.get(DiningTable, table_id)
    if table is None or table.archived or table.branch_id != branch_id:
        raise not_found()
    _lock(db, f"table:{table_id}")
    if _occupant(db, table_id):
        raise _taken(f"{table.name} already has an open ticket")


@router.get("/floor")
def floor(ctx: CurrentCtx, db: Db, branch_id: UUID):
    _branch(db, ctx, branch_id, "sales.view")
    out = []
    for t in db.scalars(select(DiningTable).where(DiningTable.branch_id == branch_id, ~DiningTable.archived)
                        .order_by(DiningTable.area, DiningTable.name)):
        ticket = _occupant(db, t.id)
        out.append(_table(t) | {"ticket": ticket and _ticket(db, ticket)})
    return out


# --- tickets ---

class TicketIn(BaseModel):
    id: UUID
    branch_id: UUID
    order_type: Literal["dine_in", "takeaway", "pickup", "delivery"]
    table_id: UUID | None = None
    guests: int = Field(1, ge=1, le=200)
    customer_id: UUID | None = None
    customer_name: str = Field("", max_length=200)
    phone: str = Field("", max_length=50)


class ItemIn(BaseModel):
    id: UUID
    product_id: UUID
    quantity: Quantity
    modifiers: list[UUID] = Field([], max_length=30)
    note: str = Field("", max_length=300)


class ItemsIn(BaseModel):
    items: list[ItemIn] = Field(min_length=1, max_length=100)


class Reason(BaseModel):
    reason: Name


class Move(BaseModel):
    table_id: UUID | None = None
    server_id: UUID | None = None


class Merge(BaseModel):
    from_id: UUID


class Split(BaseModel):
    quantity: Quantity


class BillIn(BaseModel):
    items: list[UUID] | None = Field(None, max_length=500)  # none: everything not yet billed


def _open(db: Session, ctx: Ctx, data: TicketIn, simulated: bool = False) -> Ticket:
    _lock(db, f"tickets:{ctx.tenant_id}")
    count = db.scalar(select(func.count()).select_from(Ticket))
    row = Ticket(tenant_id=ctx.tenant_id, number=f"K-{count + 1:05d}", server_id=ctx.user_id, simulated=simulated,
                 **data.model_dump())
    db.add(row)
    db.flush()
    _audit(db, ctx, "ticket.open", "ticket", row.id, number=row.number, order_type=row.order_type)
    return row


@router.post("/tickets", status_code=201)
def open_ticket(data: TicketIn, ctx: CurrentCtx, db: Db):
    _branch(db, ctx, data.branch_id, "sales.create")
    existing = db.get(Ticket, data.id)
    if existing:
        return _ticket(db, existing)
    if data.table_id:
        _free_table(db, data.branch_id, data.table_id)
    return _ticket(db, _open(db, ctx, data))


@router.get("/tickets")
def tickets(ctx: CurrentCtx, db: Db, branch_id: UUID):
    _branch(db, ctx, branch_id, "sales.view")
    rows = db.scalars(select(Ticket).where(Ticket.branch_id == branch_id, ~Ticket.cancelled)
                      .order_by(Ticket.created_at.desc()).limit(200))
    return [_ticket(db, t) for t in rows]


@router.get("/tickets/{id}")
def ticket(id: UUID, ctx: CurrentCtx, db: Db):
    return _ticket(db, _get(db, ctx, id, "sales.view", lock=False))


def _add(db: Session, ctx: Ctx, ticket: Ticket, data: ItemIn) -> None:
    if db.get(TicketItem, data.id):
        return
    product = db.get(Product, data.product_id)
    if product is None or product.archived_at:
        raise not_found()
    groups = [g for g in db.scalars(select(ModifierGroup)) if product.id in g.product_ids]
    offered = {o for g in groups for o in g.option_ids}
    if not set(data.modifiers) <= offered or len(set(data.modifiers)) != len(data.modifiers):
        raise _invalid(f"That choice is not offered with {product.name}")
    for g in groups:
        chosen = sum(m in g.option_ids for m in data.modifiers)
        if not g.min_select <= chosen <= g.max_select:
            raise _invalid(f"{g.name}: choose between {g.min_select} and {g.max_select}")
    options = [db.get(Product, m) for m in data.modifiers]
    station = next((s.id for s in db.scalars(select(Station).where(Station.branch_id == ticket.branch_id))
                    if product.category_id in s.category_ids), None)
    if station is None:  # a station with no categories takes whatever no other station claims
        station = next((s.id for s in db.scalars(select(Station).where(Station.branch_id == ticket.branch_id))
                        if not s.category_ids), None)

    def item(of: Product, id: UUID, parent: UUID | None, **extra) -> TicketItem:
        return TicketItem(id=id, tenant_id=ctx.tenant_id, ticket_id=ticket.id, product_id=of.id, name=of.name,
                          quantity=data.quantity, parent_item_id=parent, status="new",
                          unit_price=pricing.price_for(db, of, branch_id=ticket.branch_id), **extra)

    db.add(item(product, data.id, None, modifiers=[o.name for o in options], note=data.note, station_id=station))
    db.add_all(item(o, new_id(), data.id, modifiers=[], note="", station_id=None) for o in options)
    db.flush()


@router.post("/tickets/{id}/items")
def add_items(id: UUID, data: ItemsIn, ctx: CurrentCtx, db: Db):
    ticket = _editable(db, _get(db, ctx, id))
    for item in data.items:
        _add(db, ctx, ticket, item)
    return _ticket(db, ticket)


@router.post("/tickets/{id}/send")
def send(id: UUID, ctx: CurrentCtx, db: Db):
    ticket = _get(db, ctx, id)
    new = [item for item in _items(db, id) if item.status == "new"]
    for item in new:
        item.status, item.sent_at = "sent", now()
    db.flush()
    if new:
        table = ticket.table_id and db.get(DiningTable, ticket.table_id)
        hardware.kitchen_tickets(db, ticket.branch_id,
                                 f"Table {table.name}" if table else ticket.order_type.replace("_", " ").title(), new)
    return _ticket(db, ticket)


def _family(db: Session, ticket: Ticket, item_id: UUID) -> list[TicketItem]:
    """A dish and its modifiers, none of them billed yet."""
    family = [i for i in _items(db, ticket.id) if item_id in (i.id, i.parent_item_id)]
    if not any(i.id == item_id for i in family):
        raise not_found()
    if any(billing.state(db, i.document_id) for i in family):
        raise _taken("That item is already on a bill")
    if any(i.status == "void" for i in family):
        raise _taken("That item was voided")
    return family


@router.post("/tickets/{id}/items/{item_id}/void")
def void(id: UUID, item_id: UUID, data: Reason, ctx: CurrentCtx, db: Db):
    ticket = _get(db, ctx, id)
    family = _family(db, ticket, item_id)
    if any(i.status != "new" for i in family if not i.parent_item_id):
        access.require(db, ctx, "sales.void", access.Scope("branch", ticket.branch_id))  # the kitchen has it
    for item in family:
        item.status, item.reason = "void", data.reason
    db.flush()
    _audit(db, ctx, "ticket.void", "ticket", id, item=str(item_id), reason=data.reason)
    return _ticket(db, ticket)


@router.post("/tickets/{id}/items/{item_id}/comp")
def comp(id: UUID, item_id: UUID, data: Reason, ctx: CurrentCtx, db: Db):
    ticket = _get(db, ctx, id)
    access.require(db, ctx, "sales.approve", access.Scope("branch", ticket.branch_id))
    for item in _family(db, ticket, item_id):
        item.unit_price, item.reason = Decimal(0), data.reason
    db.flush()
    _audit(db, ctx, "ticket.comp", "ticket", id, item=str(item_id), reason=data.reason)
    return _ticket(db, ticket)


@router.post("/tickets/{id}/items/{item_id}/split")
def split(id: UUID, item_id: UUID, data: Split, ctx: CurrentCtx, db: Db):
    """Move part of a line onto its own line, so two people can pay separately."""
    ticket = _editable(db, _get(db, ctx, id))
    family = _family(db, ticket, item_id)
    parent = next(i for i in family if i.id == item_id)
    if not 0 < data.quantity < parent.quantity:
        raise _invalid("Split off less than the whole line")
    copy_of = new_id()
    for item in family:
        item.quantity -= data.quantity
        kept = {k: getattr(item, k) for k in ("tenant_id", "ticket_id", "product_id", "name", "unit_price", "modifiers",
                                              "note", "station_id", "status", "sent_at", "ready_at", "reason")}
        db.add(TicketItem(id=copy_of if item.id == item_id else new_id(), quantity=data.quantity,
                          parent_item_id=None if item.id == item_id else copy_of, **kept))
    db.flush()
    return _ticket(db, ticket)


@router.post("/tickets/{id}/move")
def move(id: UUID, data: Move, ctx: CurrentCtx, db: Db):
    ticket = _editable(db, _get(db, ctx, id))
    if data.table_id and data.table_id != ticket.table_id:
        _free_table(db, ticket.branch_id, data.table_id)
        ticket.table_id, ticket.order_type = data.table_id, "dine_in"
    if data.server_id:
        ticket.server_id = data.server_id
    db.flush()
    _audit(db, ctx, "ticket.move", "ticket", id, **data.model_dump(mode="json"))
    return _ticket(db, ticket)


@router.post("/tickets/{id}/merge")
def merge(id: UUID, data: Merge, ctx: CurrentCtx, db: Db):
    ticket = _editable(db, _get(db, ctx, id))
    other = _editable(db, _get(db, ctx, data.from_id))
    if other.id == ticket.id or other.branch_id != ticket.branch_id:
        raise _invalid("Choose another ticket in this branch")
    for item in _items(db, other.id):
        item.ticket_id = ticket.id
    other.cancelled = True
    ticket.guests += other.guests
    db.flush()
    _audit(db, ctx, "ticket.merge", "ticket", id, merged=str(other.id))
    return _ticket(db, ticket)


@router.post("/tickets/{id}/bill")
def bill(id: UUID, ctx: CurrentCtx, db: Db, data: BillIn | None = None):
    ticket = _get(db, ctx, id)
    wanted = data and data.items and set(data.items)
    chosen = [i for i in _items(db, id) if i.status != "void" and not billing.state(db, i.document_id)
              and (not wanted or i.id in wanted or i.parent_item_id in wanted)]
    if not chosen:
        raise _taken("There is nothing left to bill")
    lines = [(db.get(Product, i.product_id), i.quantity, i.unit_price) for i in chosen]
    percent = settings.get(db, "restaurant.service_charge_percent", branch_id=ticket.branch_id)
    food = sum((i.quantity * i.unit_price for i in chosen), Decimal(0))
    if percent and ticket.order_type == "dine_in" and food:
        charge = billing.service_product(db, ctx.tenant_id, "Service charge", "FEE-SERVICE")
        lines.append((charge, Decimal(1), Decimal(payments.money(db, ctx.tenant_id, food * percent / 100))))
    table = ticket.table_id and db.get(DiningTable, ticket.table_id)
    document = billing.raise_bill(db, ctx.tenant_id, ctx.user_id, ticket.branch_id, lines,
                                  customer_id=ticket.customer_id, salesperson_id=ticket.server_id,
                                  note=" ".join(filter(None, [ticket.number, table and table.name,
                                                              ticket.customer_name])))
    for item in chosen:
        item.document_id = document.id
    db.flush()
    return billing.summary(db, document)


@router.post("/delivery/simulate", status_code=201)
def simulate_delivery(data: dict[Literal["branch_id"], UUID], ctx: CurrentCtx, db: Db):
    """Stands in for a delivery partner until a real one is connected."""
    branch_id = data["branch_id"]
    _branch(db, ctx, branch_id, "sales.create")
    dishes = [p for p in menu(ctx, db, branch_id) if not any(g["min_select"] for g in p["groups"])]
    if not dishes:
        raise _taken("Add something to the menu first")
    ticket = _open(db, ctx, TicketIn(id=new_id(), branch_id=branch_id, order_type="delivery",
                                     customer_name="Delivery partner customer (simulated)", phone=""), simulated=True)
    _add(db, ctx, ticket, ItemIn(id=new_id(), product_id=dishes[0]["id"], quantity=Decimal(1)))
    return _ticket(db, ticket)


# --- kitchen ---

class Progress(BaseModel):
    status: Literal["preparing", "ready", "served"]


@router.get("/kitchen")
def kitchen(ctx: CurrentCtx, db: Db, branch_id: UUID, station_id: UUID | None = None):
    _branch(db, ctx, branch_id, "kitchen.view")
    query = (select(TicketItem, Ticket, DiningTable.name)
             .join(Ticket, Ticket.id == TicketItem.ticket_id)
             .outerjoin(DiningTable, DiningTable.id == Ticket.table_id)
             .where(Ticket.branch_id == branch_id, TicketItem.status.in_(STEPS[:-1]),
                    TicketItem.parent_item_id.is_(None))
             .order_by(TicketItem.sent_at, TicketItem.id))
    if station_id:
        query = query.where(TicketItem.station_id == station_id)
    return [{"id": i.id, "name": i.name, "quantity": billing.plain(i.quantity), "modifiers": i.modifiers,
             "note": i.note, "status": i.status, "ticket": t.number, "table": table, "order_type": t.order_type,
             "sent_at": i.sent_at, "minutes": int((now() - i.sent_at).total_seconds() // 60)}
            for i, t, table in db.execute(query)]


@router.post("/kitchen/{item_id}")
def progress(item_id: UUID, data: Progress, ctx: CurrentCtx, db: Db):
    item = db.get(TicketItem, item_id, with_for_update=True)
    if item is None:
        raise not_found()
    ticket = db.get(Ticket, item.ticket_id)
    _branch(db, ctx, ticket.branch_id, "kitchen.edit")
    if item.status not in STEPS or STEPS.index(data.status) <= STEPS.index(item.status):
        raise _taken(f"This item is {item.status}")
    item.status = data.status
    item.ready_at = item.ready_at or (now() if data.status in ("ready", "served") else None)
    return {"ok": True}


# --- reservations ---

class ReservationIn(BaseModel):
    branch_id: UUID
    table_id: UUID
    name: Name
    phone: str = Field("", max_length=50)
    covers: int = Field(2, ge=1, le=200)
    at: AwareDatetime
    minutes: int = Field(90, ge=15, le=600)


class ReservationStatus(BaseModel):
    status: Literal["seated", "cancelled", "no_show"]


def _reservation(db: Session, r: Reservation) -> dict:
    return {"id": r.id, "branch_id": r.branch_id, "table_id": r.table_id,
            "table": db.get(DiningTable, r.table_id).name, "name": r.name, "phone": r.phone, "covers": r.covers,
            "at": r.at, "ends_at": r.ends_at, "status": r.status}


@router.get("/reservations")
def reservations(ctx: CurrentCtx, db: Db, branch_id: UUID, on: date | None = None):
    branch = _branch(db, ctx, branch_id, "sales.view")
    query = select(Reservation).where(Reservation.branch_id == branch_id).order_by(Reservation.at)
    if on:
        day = func.date(func.timezone(branch.timezone, Reservation.at))
        query = query.where(day == on)
    else:
        query = query.where(Reservation.ends_at >= now() - timedelta(hours=12))
    return [_reservation(db, r) for r in db.scalars(query.limit(300))]


@router.post("/reservations", status_code=201)
def reserve(data: ReservationIn, ctx: CurrentCtx, db: Db):
    _branch(db, ctx, data.branch_id, "sales.create")
    table = db.get(DiningTable, data.table_id)
    if table is None or table.archived or table.branch_id != data.branch_id:
        raise not_found()
    _lock(db, f"table:{table.id}")
    ends = data.at + timedelta(minutes=data.minutes)
    if db.scalar(select(Reservation.id).where(Reservation.table_id == table.id, Reservation.status == "booked",
                                              Reservation.at < ends, Reservation.ends_at > data.at).limit(1)):
        raise _taken(f"{table.name} is already booked then")
    row = Reservation(tenant_id=ctx.tenant_id, ends_at=ends, status="booked", **data.model_dump(exclude={"minutes"}))
    db.add(row)
    db.flush()
    _audit(db, ctx, "reservation.create", "reservation", row.id, name=row.name)
    return _reservation(db, row)


@router.post("/reservations/{id}/status")
def reservation_status(id: UUID, data: ReservationStatus, ctx: CurrentCtx, db: Db):
    row = db.get(Reservation, id, with_for_update=True)
    if row is None:
        raise not_found()
    _branch(db, ctx, row.branch_id, "sales.create")
    if row.status != "booked":
        raise _taken(f"This reservation is already {row.status}")
    row.status = data.status
    _audit(db, ctx, "reservation.status", "reservation", id, status=data.status)
    return _reservation(db, row)
