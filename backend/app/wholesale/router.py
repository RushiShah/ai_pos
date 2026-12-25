"""Trade orders delivered in parts, order minimums, credit terms and statements."""
import csv
import io
from datetime import timedelta
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.access import service as access
from app.auth.deps import CurrentCtx, Db
from app.catalog import pricing
from app.catalog.models import Product
from app.core.context import Ctx
from app.core.errors import not_found
from app.core.ids import new_id
from app.core.model import now
from app.core.types import Quantity
from app.customers.models import Customer
from app.modules import billing, common
from app.modules.router import requires_module
from app.org.models import Branch
from app.payments import service as payments
from app.sales.models import Sale, SalesDocument
from app.tenants.models import Tenant
from app.users.models import User
from app.wholesale.models import DeliveryNote, Minimum, Terms, TradeOrder

router = APIRouter(prefix="/wholesale", tags=["wholesale"], dependencies=[requires_module("wholesale")])


class MinimumIn(BaseModel):
    product_id: UUID
    customer_group: str | None = Field(None, max_length=50)
    min_quantity: Quantity


class TermsIn(BaseModel):
    terms_days: int = Field(ge=0, le=365)


class OrderLine(BaseModel):
    product_id: UUID
    quantity: Quantity


class OrderIn(BaseModel):
    branch_id: UUID
    customer_id: UUID
    lines: list[OrderLine] = Field(min_length=1, max_length=500)
    salesperson_id: UUID | None = None
    note: str = Field("", max_length=500)


class ImportIn(BaseModel):
    branch_id: UUID
    customer_id: UUID
    csv: str = Field(min_length=1, max_length=100_000)


class Delivered(BaseModel):
    id: UUID
    quantity: Quantity


class Delivery(BaseModel):
    lines: list[Delivered] = Field(min_length=1, max_length=500)


@router.get("/minimums")
def minimums(ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "products.view")
    return [{"id": m.id, "product_id": m.product_id, "name": db.get(Product, m.product_id).name,
             "customer_group": m.customer_group, "min_quantity": billing.plain(m.min_quantity)}
            for m in db.scalars(select(Minimum))]


@router.put("/minimums")
def set_minimum(data: MinimumIn, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "products.edit")
    if db.get(Product, data.product_id) is None:
        raise not_found()
    group = data.customer_group or None
    row = db.scalar(select(Minimum).where(Minimum.product_id == data.product_id,
                                          Minimum.customer_group.is_not_distinct_from(group)))
    if row is None:
        row = Minimum(tenant_id=ctx.tenant_id, product_id=data.product_id, customer_group=group)
        db.add(row)
    row.min_quantity = data.min_quantity
    db.flush()
    common.record(db, ctx, "minimum.set", "product", data.product_id, minimum=str(data.min_quantity), group=group)
    return {"ok": True}


@router.put("/terms/{customer_id}")
def set_terms(customer_id: UUID, data: TermsIn, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "customers.edit")
    buyer = common.customer(db, customer_id)
    row = db.scalar(select(Terms).where(Terms.customer_id == buyer.id))
    if row is None:
        row = Terms(tenant_id=ctx.tenant_id, customer_id=buyer.id)
        db.add(row)
    row.terms_days = data.terms_days
    db.flush()
    common.record(db, ctx, "terms.set", "customer", buyer.id, terms_days=data.terms_days)
    return {"ok": True}


def _show(db: Session, order: TradeOrder) -> dict:
    notes = db.scalars(select(DeliveryNote).where(DeliveryNote.order_id == order.id).order_by(DeliveryNote.number)).all()
    lines = [{**x, "backorder": billing.plain(Decimal(x["quantity"]) - Decimal(x["delivered"]))} for x in order.lines]
    total = sum((Decimal(x["quantity"]) * Decimal(x["unit_price"]) for x in order.lines), Decimal(0))
    return {"id": order.id, "number": order.number, "branch_id": order.branch_id, "customer_id": order.customer_id,
            "customer": db.get(Customer, order.customer_id).name, "status": order.status, "note": order.note,
            "salesperson": db.get(User, order.salesperson_id).name, "created_at": order.created_at, "lines": lines,
            "total": payments.money(db, order.tenant_id, total),
            "deliveries": [{"id": n.id, "number": n.number, "at": n.created_at, "text": n.text,
                            "payment": billing.state(db, n.document_id),
                            "bill": billing.summary(db, db.get(SalesDocument, n.document_id))} for n in notes]}


def _create(db: Session, ctx: Ctx, data: OrderIn) -> TradeOrder:
    common.branch(db, ctx, data.branch_id, "sales.create")
    return place(db, ctx, data)


def place(db: Session, ctx: Ctx, data: OrderIn) -> TradeOrder:
    """Price and record an order. Permission is the caller's job."""
    buyer = common.customer(db, data.customer_id)
    if data.salesperson_id and db.get(User, data.salesperson_id) is None:
        raise not_found()
    wanted: dict[UUID, Decimal] = {}
    for line in data.lines:
        wanted[line.product_id] = wanted.get(line.product_id, Decimal(0)) + line.quantity
    lines = []
    for product_id, quantity in wanted.items():
        product = db.get(Product, product_id)
        if product is None or product.archived_at:
            raise not_found()
        least = db.scalar(select(func.max(Minimum.min_quantity)).where(
            Minimum.product_id == product_id,
            or_(Minimum.customer_group.is_(None), Minimum.customer_group == buyer.price_group)))
        if least and quantity < least:
            raise common.invalid(f"{product.name}: order at least {billing.plain(least)}")
        price = pricing.price_for(db, product, branch_id=data.branch_id, quantity=quantity,
                                  customer_group=buyer.price_group)
        lines.append({"id": str(new_id()), "product_id": str(product_id), "name": product.name,
                      "quantity": billing.plain(quantity), "delivered": "0", "unit_price": f"{price:.4f}"})
    common.lock(db, f"trade:{ctx.tenant_id}")
    count = db.scalar(select(func.count()).select_from(TradeOrder))
    order = TradeOrder(tenant_id=ctx.tenant_id, number=f"WO-{count + 1:05d}", branch_id=data.branch_id,
                       customer_id=buyer.id, salesperson_id=data.salesperson_id or ctx.user_id, lines=lines,
                       status="open", note=data.note)
    db.add(order)
    db.flush()
    common.record(db, ctx, "trade_order.create", "trade_order", order.id, number=order.number)
    return order


@router.post("/orders", status_code=201)
def create(data: OrderIn, ctx: CurrentCtx, db: Db):
    return _show(db, _create(db, ctx, data))


@router.post("/orders/import")
def import_order(data: ImportIn, ctx: CurrentCtx, db: Db):
    """A customer's list of SKUs and quantities. Nothing is created unless every line reads."""
    common.branch(db, ctx, data.branch_id, "sales.create")
    lines, errors = [], []
    for number, row in enumerate(csv.DictReader(io.StringIO(data.csv.lstrip("\ufeff"))), start=2):
        sku, quantity = (row.get("sku") or "").strip(), (row.get("quantity") or "").strip()
        product = sku and db.scalar(select(Product).where(func.lower(Product.sku) == sku.lower(),
                                                          Product.archived_at.is_(None)))
        if not product:
            errors.append(f"Line {number}: no product with SKU {sku}")
            continue
        try:
            lines.append(OrderLine(product_id=product.id, quantity=quantity))
        except ValueError:
            errors.append(f"Line {number}: {quantity!r} is not a quantity")
    if errors or not lines:
        return {"order": None, "errors": errors or ["The file needs the columns sku and quantity"]}
    order = _create(db, ctx, OrderIn(branch_id=data.branch_id, customer_id=data.customer_id, lines=lines))
    return {"order": _show(db, order), "errors": []}


@router.get("/orders")
def orders(ctx: CurrentCtx, db: Db, branch_id: UUID):
    common.branch(db, ctx, branch_id, "sales.view")
    return [_show(db, o) for o in db.scalars(select(TradeOrder).where(TradeOrder.branch_id == branch_id)
                                             .order_by(TradeOrder.created_at.desc()).limit(300))]


def _get(db: Session, ctx: Ctx, id: UUID, permission: str = "sales.create") -> TradeOrder:
    order = db.get(TradeOrder, id, with_for_update=True)
    if order is None:
        raise not_found()
    common.branch(db, ctx, order.branch_id, permission)
    return order


@router.get("/orders/{id}")
def one(id: UUID, ctx: CurrentCtx, db: Db):
    return _show(db, _get(db, ctx, id, "sales.view"))


@router.post("/orders/{id}/deliver")
def deliver(id: UUID, data: Delivery, ctx: CurrentCtx, db: Db):
    """A delivery note and a bill for what actually goes; the rest stays on back order."""
    order = _get(db, ctx, id)
    if order.status not in ("open", "part_delivered"):
        raise common.conflict(f"This order is {order.status.replace('_', ' ')}")
    lines = [dict(x) for x in order.lines]
    going = []
    for item in data.lines:
        line = next((x for x in lines if x["id"] == str(item.id)), None)
        if line is None:
            raise not_found()
        if Decimal(line["delivered"]) + item.quantity > Decimal(line["quantity"]):
            raise common.invalid(f"{line['name']}: more than was ordered")
        line["delivered"] = billing.plain(Decimal(line["delivered"]) + item.quantity)
        going.append((line, item.quantity))
    order.lines = lines
    order.status = "delivered" if all(Decimal(x["delivered"]) >= Decimal(x["quantity"]) for x in lines) \
        else "part_delivered"
    document = billing.raise_bill(
        db, ctx.tenant_id, ctx.user_id, order.branch_id,
        [(db.get(Product, UUID(x["product_id"])), q, Decimal(x["unit_price"])) for x, q in going],
        customer_id=order.customer_id, salesperson_id=order.salesperson_id, note=order.number)
    count = db.scalar(select(func.count()).select_from(DeliveryNote))
    number = f"DN-{count + 1:05d}"
    buyer = db.get(Customer, order.customer_id)
    text = "\n".join([db.get(Tenant, ctx.tenant_id).name, f"Delivery note {number} for order {order.number}",
                      f"To: {buyer.name} {buyer.phone or ''}".strip(), "",
                      *[f"{billing.plain(q)} x {x['name']}" for x, q in going], "", "Received by: ______________"])
    db.add(DeliveryNote(tenant_id=ctx.tenant_id, order_id=order.id, number=number, document_id=document.id,
                        text=text, lines=[{"name": x["name"], "quantity": billing.plain(q)} for x, q in going]))
    db.flush()
    common.record(db, ctx, "trade_order.deliver", "trade_order", order.id, delivery=number)
    return _show(db, order)


@router.post("/orders/{id}/cancel")
def cancel(id: UUID, ctx: CurrentCtx, db: Db):
    """Gives up on what has not been delivered. Delivered goods stay billed."""
    order = _get(db, ctx, id)
    if order.status not in ("open", "part_delivered"):
        raise common.conflict(f"This order is {order.status.replace('_', ' ')}")
    order.status = "cancelled"
    db.flush()
    common.record(db, ctx, "trade_order.cancel", "trade_order", order.id)
    return _show(db, order)


@router.get("/statements/{customer_id}")
def statement(customer_id: UUID, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "customers.view")
    return statement_for(db, ctx, common.customer(db, customer_id))


def statement_for(db: Session, ctx: Ctx, buyer: Customer) -> dict:
    """What one customer owes, sale by sale."""
    tenant = db.get(Tenant, ctx.tenant_id)
    days = db.scalar(select(Terms.terms_days).where(Terms.customer_id == buyer.id)) or 0

    def money(v):
        return payments.money(db, ctx.tenant_id, v)

    sales = db.scalars(select(Sale).where(Sale.customer_id == buyer.id, payments.unpaid())
                       .order_by(Sale.sold_at)).all()
    covered = payments.covered_by_sale(db, [s.id for s in sales])
    rows, balance, overdue = [], Decimal(0), Decimal(0)
    for s in sales:
        zone = ZoneInfo(db.get(Branch, s.branch_id).timezone)
        sold = s.sold_at.astimezone(zone).date()
        due, owing = sold + timedelta(days=days), s.total - covered[s.id]
        late = max((now().astimezone(zone).date() - due).days, 0)
        balance += owing
        overdue += owing if late else 0
        rows.append({"number": s.number, "date": str(sold), "due": str(due), "days_overdue": late,
                     "total": money(s.total), "balance": money(owing)})
    text = "\n".join([tenant.name, f"Statement for {buyer.name}", f"Payment terms: {days} days", "",
                      *[f"{r['date']}  {r['number']}  total {r['total']}  owing {r['balance']}  due {r['due']}"
                        for r in rows], "",
                      f"Balance {tenant.currency} {money(balance)}", f"Overdue {tenant.currency} {money(overdue)}"])
    return {"customer": buyer.name, "terms_days": days, "rows": rows, "balance": money(balance),
            "overdue": money(overdue), "text": text}
