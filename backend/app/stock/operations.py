"""Transfers, counts, reorder rules, batches and valuation."""
from datetime import date, timedelta
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.access import service as access
from app.audit import service as audit
from app.auth.deps import CurrentCtx, Db
from app.catalog.models import Product
from app.core.errors import AppError, not_found
from app.core.model import now
from app.core.types import Quantity
from app.org.models import Warehouse
from app.payments.service import lock, money
from app.purchasing.models import PurchaseOrder
from app.sales.models import Sale, SalesDocument
from app.settings_ import service as settings
from app.stock import service
from app.stock.models import Batch, Count, ReorderRule, StockMovement, Transfer

router = APIRouter(tags=["stock"])

Level = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=3)]


class Wanted(BaseModel):
    product_id: UUID
    quantity: Quantity


class TransferIn(BaseModel):
    from_warehouse_id: UUID
    to_warehouse_id: UUID
    lines: list[Wanted] = Field(min_length=1, max_length=500)
    note: str = Field("", max_length=500)


class Arrived(BaseModel):
    product_id: UUID
    quantity: Level


class Receipt(BaseModel):
    lines: list[Arrived] = Field(max_length=500)


class CountIn(BaseModel):
    warehouse_id: UUID
    product_ids: list[UUID] = Field([], max_length=2000)  # empty: everything held there
    blind: bool = True


class Counted(BaseModel):
    product_id: UUID
    counted: Level


class Submission(BaseModel):
    lines: list[Counted] = Field(max_length=2000)


class Rule(BaseModel):
    product_id: UUID
    warehouse_id: UUID
    reorder_point: Level
    reorder_quantity: Level
    safety_stock: Level = Decimal(0)
    bin: str = Field("", max_length=50)


def number(value: Decimal) -> str:
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return text or "0"


def _may(db, ctx, warehouse_id: UUID, permission: str) -> Warehouse:
    """The warehouse, hidden from someone who may not even see it."""
    warehouse = db.get(Warehouse, warehouse_id)
    scope = access.Scope("warehouse", warehouse_id)
    if warehouse is None or not access.can(db, ctx, "inventory.view", scope):
        raise not_found()
    access.require(db, ctx, permission, scope)
    return warehouse


def warehouses(db, ctx) -> set[UUID]:
    allowed = access.allowed_ids(db, ctx, "inventory.view", "warehouse")
    if allowed is None:
        return set(db.scalars(select(Warehouse.id)))
    if not allowed:
        raise AppError(403, "forbidden", "You do not have permission to do this")
    return set(allowed)


def _next(db, ctx, model, prefix: str) -> str:
    lock(db, f"{ctx.tenant_id}:{prefix}")
    return f"{prefix}-{db.scalar(select(func.count()).select_from(model)) + 1:06d}"


def _product(db, id: UUID) -> Product:
    product = db.get(Product, id)
    if product is None:
        raise not_found()
    if not product.track_stock:
        raise AppError(422, "validation_error", f"Stock is not kept for {product.name}")
    return product


def _audit(db, ctx, action: str, row, **after) -> None:
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action=action, entity_type="stock",
                 entity_id=row.id, after=after or None, ip=ctx.ip)


# --- transfers ---

def _transfer(db, t: Transfer) -> dict:
    return {"id": t.id, "number": t.number, "status": t.status, "note": t.note, "created_at": t.created_at,
            "from_warehouse_id": t.from_warehouse_id, "to_warehouse_id": t.to_warehouse_id,
            "from": db.get(Warehouse, t.from_warehouse_id).name, "to": db.get(Warehouse, t.to_warehouse_id).name,
            "lines": t.lines}


def _locked(db, ctx, model, id: UUID):
    row = db.get(model, id, with_for_update=True)
    if row is None:
        raise not_found()
    return row


@router.post("/stock/transfers", status_code=201)
def create_transfer(data: TransferIn, ctx: CurrentCtx, db: Db):
    if data.from_warehouse_id == data.to_warehouse_id:
        raise AppError(422, "validation_error", "Choose two different warehouses")
    # whoever needs the stock may ask for it; only the sending side releases it
    _may(db, ctx, data.to_warehouse_id, "inventory.create")
    if db.get(Warehouse, data.from_warehouse_id) is None:
        raise not_found()
    if len({line.product_id for line in data.lines}) != len(data.lines):
        raise AppError(422, "validation_error", "List each product once")
    lines = [{"product_id": str(w.product_id), "name": _product(db, w.product_id).name,
              "quantity": number(w.quantity), "received": None} for w in data.lines]
    row = Transfer(tenant_id=ctx.tenant_id, number=_next(db, ctx, Transfer, "TR"), status="requested", lines=lines,
                   from_warehouse_id=data.from_warehouse_id, to_warehouse_id=data.to_warehouse_id, note=data.note,
                   created_by=ctx.user_id)
    db.add(row)
    db.flush()
    _audit(db, ctx, "transfer.request", row, number=row.number)
    return _transfer(db, row)


@router.get("/stock/transfers")
def transfers(ctx: CurrentCtx, db: Db):
    mine = warehouses(db, ctx)
    rows = db.scalars(select(Transfer).where(Transfer.from_warehouse_id.in_(mine) | Transfer.to_warehouse_id.in_(mine))
                      .order_by(Transfer.number.desc()).limit(300))
    return [_transfer(db, t) for t in rows]


@router.post("/stock/transfers/{id}/dispatch")
def dispatch(id: UUID, ctx: CurrentCtx, db: Db):
    row = _locked(db, ctx, Transfer, id)
    _may(db, ctx, row.from_warehouse_id, "inventory.edit")
    if row.status != "requested":
        raise AppError(409, "not_requested", "Only a requested transfer can be dispatched")
    for line in row.lines:
        service.record(db, ctx.tenant_id, ctx.user_id, UUID(line["product_id"]), row.from_warehouse_id,
                       "transfer_out", Decimal(line["quantity"]), f"Transfer {row.number}", source=("transfer", row.id),
                       allow_negative=settings.get(db, "inventory.allow_negative"))
    row.status, row.dispatched_by = "dispatched", ctx.user_id
    _audit(db, ctx, "transfer.dispatch", row)
    return _transfer(db, row)


@router.post("/stock/transfers/{id}/cancel")
def cancel_transfer(id: UUID, ctx: CurrentCtx, db: Db):
    row = _locked(db, ctx, Transfer, id)
    _may(db, ctx, row.to_warehouse_id, "inventory.create")
    if row.status != "requested":
        raise AppError(409, "not_requested", "Goods already sent cannot be cancelled")
    row.status = "cancelled"
    _audit(db, ctx, "transfer.cancel", row)
    return _transfer(db, row)


@router.post("/stock/transfers/{id}/receive")
def receive(id: UUID, data: Receipt, ctx: CurrentCtx, db: Db):
    row = _locked(db, ctx, Transfer, id)
    _may(db, ctx, row.to_warehouse_id, "inventory.edit")
    if row.status != "dispatched":
        raise AppError(409, "not_dispatched", "Only a dispatched transfer can be received")
    arrived = {str(a.product_id): a.quantity for a in data.lines}
    if set(arrived) - {line["product_id"] for line in row.lines}:
        raise AppError(422, "validation_error", "That product is not on this transfer")
    lines = []
    for line in row.lines:
        quantity = arrived.get(line["product_id"], Decimal(line["quantity"]))
        if quantity > Decimal(line["quantity"]):
            raise AppError(422, "validation_error", f"More {line['name']} than was sent")
        # into the same batches it left from
        sent = db.execute(select(StockMovement.batch_id, -StockMovement.quantity, StockMovement.unit_cost).where(
            StockMovement.source_id == row.id, StockMovement.kind == "transfer_out",
            StockMovement.product_id == UUID(line["product_id"])).order_by(StockMovement.id))
        left = quantity
        for batch_id, amount, cost in sent:
            part = min(amount, left)
            if part > 0:
                service.record(db, ctx.tenant_id, ctx.user_id, UUID(line["product_id"]), row.to_warehouse_id,
                               "transfer_in", part, f"Transfer {row.number}", source=("transfer", row.id),
                               batch_id=batch_id, unit_cost=cost, pick=False)
                left -= part
        lines.append({**line, "received": number(quantity)})
    row.lines, row.status, row.received_by = lines, "received", ctx.user_id
    _audit(db, ctx, "transfer.receive", row, lines=lines)
    return _transfer(db, row)


# --- counts ---

def _count(db, c: Count) -> dict:
    lines = c.lines
    if c.status == "open" and c.blind:
        lines = [{**line, "expected": None} for line in lines]
    return {"id": c.id, "number": c.number, "status": c.status, "blind": c.blind, "warehouse_id": c.warehouse_id,
            "warehouse": db.get(Warehouse, c.warehouse_id).name, "created_at": c.created_at, "lines": lines}


@router.post("/stock/counts", status_code=201)
def start_count(data: CountIn, ctx: CurrentCtx, db: Db):
    _may(db, ctx, data.warehouse_id, "inventory.create")
    ids = data.product_ids or list(db.scalars(select(StockMovement.product_id)
                                             .where(StockMovement.warehouse_id == data.warehouse_id).distinct()))
    products = sorted((_product(db, id) for id in set(ids)), key=lambda p: p.name)
    if not products:
        raise AppError(422, "validation_error", "There is nothing to count there")
    lines = [{"product_id": str(p.id), "name": p.name, "expected": None, "counted": None, "variance": None}
             for p in products]
    if not data.blind:
        for line in lines:
            line["expected"] = number(service.on_hand(db, UUID(line["product_id"]), data.warehouse_id))
    row = Count(tenant_id=ctx.tenant_id, number=_next(db, ctx, Count, "CNT"), warehouse_id=data.warehouse_id,
                status="open", blind=data.blind, lines=lines, created_by=ctx.user_id)
    db.add(row)
    db.flush()
    _audit(db, ctx, "count.start", row, number=row.number)
    return _count(db, row)


@router.get("/stock/counts")
def counts(ctx: CurrentCtx, db: Db):
    rows = db.scalars(select(Count).where(Count.warehouse_id.in_(warehouses(db, ctx)))
                      .order_by(Count.number.desc()).limit(200))
    return [_count(db, c) for c in rows]


@router.post("/stock/counts/{id}/submit")
def submit_count(id: UUID, data: Submission, ctx: CurrentCtx, db: Db):
    row = _locked(db, ctx, Count, id)
    _may(db, ctx, row.warehouse_id, "inventory.create")
    if row.status not in ("open", "review"):
        raise AppError(409, "not_open", "This count is already finished")
    counted = {str(c.product_id): c.counted for c in data.lines}
    if set(counted) != {line["product_id"] for line in row.lines}:
        raise AppError(422, "validation_error", "Give a figure for every product on the count")
    lines = []
    for line in row.lines:
        expected = service.on_hand(db, UUID(line["product_id"]), row.warehouse_id)
        found = counted[line["product_id"]]
        lines.append({**line, "expected": number(expected), "counted": number(found),
                      "variance": number(found - expected)})
    row.lines, row.status = lines, "review"
    _audit(db, ctx, "count.submit", row)
    return _count(db, row)


@router.post("/stock/counts/{id}/post")
def post_count(id: UUID, ctx: CurrentCtx, db: Db):
    row = _locked(db, ctx, Count, id)
    _may(db, ctx, row.warehouse_id, "inventory.approve")
    if row.status != "review":
        raise AppError(409, "not_in_review", "Submit the figures before approving")
    for line in row.lines:
        variance = Decimal(line["variance"])
        if variance:
            service.record(db, ctx.tenant_id, ctx.user_id, UUID(line["product_id"]), row.warehouse_id, "count",
                           variance, f"Count {row.number}", source=("count", row.id), allow_negative=True)
    row.status, row.posted_by = "posted", ctx.user_id
    _audit(db, ctx, "count.post", row)
    return _count(db, row)


@router.post("/stock/counts/{id}/cancel")
def cancel_count(id: UUID, ctx: CurrentCtx, db: Db):
    row = _locked(db, ctx, Count, id)
    _may(db, ctx, row.warehouse_id, "inventory.create")
    if row.status == "posted":
        raise AppError(409, "not_open", "A posted count cannot be cancelled")
    row.status = "cancelled"
    _audit(db, ctx, "count.cancel", row)
    return _count(db, row)


# --- levels and reordering ---

def reserved(db, warehouse: Warehouse) -> dict[str, Decimal]:
    """What open sales orders hold, taken from the branch's selling warehouse."""
    selling = db.scalar(select(Warehouse.id).where(Warehouse.branch_id == warehouse.branch_id,
                                                   Warehouse.purpose == "sellable", Warehouse.archived_at.is_(None))
                        .order_by(Warehouse.id).limit(1))
    out: dict[str, Decimal] = {}
    if selling != warehouse.id:
        return out
    for lines in db.scalars(select(SalesDocument.lines).where(
            SalesDocument.kind == "order", SalesDocument.status == "open",
            SalesDocument.branch_id == warehouse.branch_id)):
        for line in lines:
            out[line["product_id"]] = out.get(line["product_id"], Decimal(0)) + Decimal(line["quantity"])
    return out


def incoming(db, warehouse_id: UUID) -> dict[str, Decimal]:
    out: dict[str, Decimal] = {}
    for lines in db.scalars(select(Transfer.lines).where(Transfer.to_warehouse_id == warehouse_id,
                                                         Transfer.status == "dispatched")):
        for line in lines:
            out[line["product_id"]] = out.get(line["product_id"], Decimal(0)) + Decimal(line["quantity"])
    for lines in db.scalars(select(PurchaseOrder.lines).where(
            PurchaseOrder.warehouse_id == warehouse_id, PurchaseOrder.status.in_(("approved", "part_received")))):
        for line in lines:
            due = Decimal(line["quantity"]) - Decimal(line["received"])
            out[line["product_id"]] = out.get(line["product_id"], Decimal(0)) + due
    return out


def _levels(db, warehouse: Warehouse) -> list[dict]:
    held = {str(p): q for p, q in db.execute(
        select(StockMovement.product_id, func.sum(StockMovement.quantity))
        .where(StockMovement.warehouse_id == warehouse.id).group_by(StockMovement.product_id))}
    rules = {str(r.product_id): r for r in db.scalars(select(ReorderRule)
                                                      .where(ReorderRule.warehouse_id == warehouse.id))}
    holds, coming = reserved(db, warehouse), incoming(db, warehouse.id)
    out = []
    for id in set(held) | set(rules) | set(holds) | set(coming):
        product = db.get(Product, UUID(id))
        if product is None or not product.track_stock:
            continue
        on_hand, taken, due, rule = (held.get(id, Decimal(0)), holds.get(id, Decimal(0)),
                                     coming.get(id, Decimal(0)), rules.get(id))
        out.append({"product_id": id, "name": product.name, "sku": product.sku, "warehouse_id": warehouse.id,
                    "warehouse": warehouse.name, "on_hand": number(on_hand), "reserved": number(taken),
                    "available": number(on_hand - taken), "incoming": number(due),
                    "reorder_point": rule and number(rule.reorder_point),
                    "reorder_quantity": rule and number(rule.reorder_quantity),
                    "safety_stock": rule and number(rule.safety_stock), "bin": rule.bin if rule else ""})
    return sorted(out, key=lambda r: r["name"])


def _all_levels(db, ctx, warehouse_id: UUID | None) -> list[dict]:
    mine = warehouses(db, ctx)
    if warehouse_id:
        mine &= {warehouse_id}
    rows = db.scalars(select(Warehouse).where(Warehouse.id.in_(mine), Warehouse.archived_at.is_(None))
                      .order_by(Warehouse.name))
    return [level for w in rows for level in _levels(db, w)]


@router.get("/stock/levels")
def levels(ctx: CurrentCtx, db: Db, warehouse_id: UUID | None = None):
    return _all_levels(db, ctx, warehouse_id)


def suggested(level: dict) -> Decimal | None:
    """How much to order, once what is free and on its way has fallen to the reorder point."""
    if not level["reorder_point"] or not Decimal(level["reorder_point"]):
        return None
    expected = Decimal(level["available"]) + Decimal(level["incoming"])
    point = Decimal(level["reorder_point"])
    if expected > point:
        return None
    return max(Decimal(level["reorder_quantity"]), point + Decimal(level["safety_stock"]) - expected)


@router.get("/stock/suggestions")
def suggestions(ctx: CurrentCtx, db: Db, warehouse_id: UUID | None = None):
    return [{**level, "suggested": number(amount)} for level in _all_levels(db, ctx, warehouse_id)
            if (amount := suggested(level)) is not None]


@router.put("/stock/reorder")
def set_rule(data: Rule, ctx: CurrentCtx, db: Db):
    _may(db, ctx, data.warehouse_id, "inventory.edit")
    _product(db, data.product_id)
    row = db.scalar(select(ReorderRule).where(ReorderRule.product_id == data.product_id,
                                              ReorderRule.warehouse_id == data.warehouse_id))
    if row is None:
        row = ReorderRule(tenant_id=ctx.tenant_id, **data.model_dump())
        db.add(row)
    else:
        for field, value in data.model_dump().items():
            setattr(row, field, value)
    db.flush()
    _audit(db, ctx, "reorder.set", row, **data.model_dump(mode="json"))
    return {"ok": True}


# --- batches ---

@router.get("/stock/batches")
def batches(ctx: CurrentCtx, db: Db, product_id: UUID | None = None, expiring_days: int | None = None):
    query = (select(Batch, Product.name, func.sum(StockMovement.quantity))
             .join(StockMovement, StockMovement.batch_id == Batch.id).join(Product, Product.id == Batch.product_id)
             .where(StockMovement.warehouse_id.in_(warehouses(db, ctx)))
             .group_by(Batch.id, Batch.tenant_id, Product.name).having(func.sum(StockMovement.quantity) != 0)
             .order_by(Batch.expiry.asc().nulls_last(), Product.name, Batch.code))
    if product_id:
        query = query.where(Batch.product_id == product_id)
    if expiring_days is not None:
        query = query.where(Batch.expiry <= date.today() + timedelta(days=min(max(expiring_days, 0), 3650)))
    return [{"id": b.id, "product_id": b.product_id, "name": name, "code": b.code, "expiry": b.expiry,
             "expired": bool(b.expiry and b.expiry < date.today()), "on_hand": number(total)}
            for b, name, total in db.execute(query.limit(2000))]


@router.get("/stock/batches/{id}/trace")
def trace(id: UUID, ctx: CurrentCtx, db: Db):
    """Where a batch came from and who took it: what a recall needs."""
    batch = db.get(Batch, id)
    if batch is None:
        raise not_found()
    moves = db.scalars(select(StockMovement).where(StockMovement.batch_id == id,
                                                   StockMovement.warehouse_id.in_(warehouses(db, ctx)))
                       .order_by(StockMovement.id)).all()
    taken: dict[UUID, Decimal] = {}
    for m in moves:
        if m.kind == "sell":
            taken[m.source_id] = taken.get(m.source_id, Decimal(0)) - m.quantity
    sales = []
    for sale_id, quantity in taken.items():
        sale = db.get(Sale, sale_id)
        customer = (sale and sale.payload["customer"]) or {}
        if sale:
            sales.append({"number": sale.number, "quantity": number(quantity), "sold_at": sale.sold_at,
                          "customer": customer.get("name") or None, "phone": customer.get("phone") or None})
    return {"code": batch.code, "expiry": batch.expiry, "name": db.get(Product, batch.product_id).name,
            "movements": [{"kind": m.kind, "quantity": number(m.quantity), "at": m.created_at, "reason": m.reason,
                           "warehouse": db.get(Warehouse, m.warehouse_id).name} for m in moves],
            "sales": sales}


# --- valuation ---

@router.get("/stock/valuation")
def valuation(ctx: CurrentCtx, db: Db, warehouse_id: UUID | None = None):
    if access.allowed_ids(db, ctx, "costs.view", "branch") == set():
        raise AppError(403, "forbidden", "You do not have permission to see what stock cost")
    mine = warehouses(db, ctx)
    if warehouse_id:
        mine &= {warehouse_id}
    method = settings.get(db, "inventory.costing_method")
    held = db.execute(select(StockMovement.product_id, func.sum(StockMovement.quantity))
                      .where(StockMovement.warehouse_id.in_(mine)).group_by(StockMovement.product_id)
                      .having(func.sum(StockMovement.quantity) > 0))
    rows, total = [], Decimal(0)
    for product_id, quantity in held:
        product = db.get(Product, product_id)
        cost = product.cost or Decimal(0)
        # what is on the shelf is taken to be the newest receipts
        layers = db.execute(select(StockMovement.quantity, StockMovement.unit_cost, StockMovement.created_at).where(
            StockMovement.product_id == product_id, StockMovement.kind == "receive",
            StockMovement.warehouse_id.in_(mine)).order_by(StockMovement.id.desc()))
        left, value, oldest = quantity, Decimal(0), None
        for amount, unit_cost, at in layers:
            part = min(amount, left)
            value += part * (unit_cost if unit_cost is not None else cost)
            left -= part
            oldest = at
            if not left:
                break
        value += left * cost
        if method == "average":
            value = quantity * cost
        if method == "specific" and product.tracking == "serial":
            units = db.execute(select(StockMovement.batch_id).where(
                StockMovement.product_id == product_id, StockMovement.warehouse_id.in_(mine),
                StockMovement.batch_id.is_not(None)).group_by(StockMovement.batch_id)
                .having(func.sum(StockMovement.quantity) > 0))
            value = sum((service.receipt_cost(db, b) or cost for b, in units), Decimal(0))
        elif method == "specific":
            value = quantity * cost
        if product.consignment_supplier_id:
            value = Decimal(0)  # still the supplier's until it sells
        total += value
        rows.append({"product_id": product_id, "name": product.name, "sku": product.sku, "quantity": number(quantity),
                     "value": money(db, ctx.tenant_id, value),
                     "age_days": None if oldest is None else (now() - oldest).days})
    return {"method": method, "total": money(db, ctx.tenant_id, total), "rows": sorted(rows, key=lambda r: r["name"])}
