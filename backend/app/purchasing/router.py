"""Suppliers, purchase orders, goods receipts, invoices, payments and returns."""
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.access import service as access
from app.audit import service as audit
from app.auth.deps import CurrentCtx, Db
from app.auth.schemas import Name
from app.core.errors import AppError, not_found
from app.core.model import now
from app.core.types import Money, Quantity
from app.finance import service as finance
from app.finance.models import MoneyAccount
from app.org.models import Warehouse
from app.payments.service import lock, money
from app.purchasing.models import (GoodsReceipt, PurchaseOrder, PurchaseReturn, Supplier, SupplierInvoice,
                                   SupplierPayment, SupplierProduct)
from app.stock import operations, service as stock

router = APIRouter(tags=["purchasing"])

OPEN = ("approved", "part_received")
PAYABLE = ("matched", "approved")


class SupplierIn(BaseModel):
    name: Name
    contact: str = Field("", max_length=200)
    email: str = Field("", max_length=200)
    phone: str = Field("", max_length=50)
    address: str = Field("", max_length=500)
    tax_number: str = Field("", max_length=100)
    terms_days: int = Field(0, ge=0, le=365)
    payment_details: str = Field("", max_length=500)


class PriceIn(BaseModel):
    product_id: UUID
    sku: str = Field("", max_length=100)
    price: Money
    lead_days: int = Field(0, ge=0, le=365)


class OrderLine(BaseModel):
    product_id: UUID
    quantity: Quantity
    unit_cost: Money | None = None  # the supplier's price when left out


class OrderIn(BaseModel):
    supplier_id: UUID
    warehouse_id: UUID
    lines: list[OrderLine] = Field(min_length=1, max_length=500)
    expected_on: date | None = None
    note: str = Field("", max_length=500)


class Suggested(BaseModel):
    supplier_id: UUID
    warehouse_id: UUID


class ReceivedLine(BaseModel):
    product_id: UUID
    quantity: Quantity
    unit_cost: Money
    batch: str | None = Field(None, max_length=100)
    expiry: date | None = None
    serials: list[Annotated[str, Field(min_length=1, max_length=100)]] | None = Field(None, max_length=500)


class ReceiptIn(BaseModel):
    supplier_id: UUID
    warehouse_id: UUID
    order_id: UUID | None = None
    lines: list[ReceivedLine] = Field(min_length=1, max_length=500)
    note: str = Field("", max_length=500)


class GoodsLine(BaseModel):
    product_id: UUID
    quantity: Quantity
    unit_cost: Money
    batch: str | None = Field(None, max_length=100)


class InvoiceIn(BaseModel):
    supplier_id: UUID
    order_id: UUID | None = None
    number: Name
    invoice_date: date
    lines: list[GoodsLine] = Field(min_length=1, max_length=500)
    tax: Money = Decimal(0)
    total: Money


class PaymentOut(BaseModel):
    supplier_id: UUID
    amount: Money = Field(gt=0)
    method: Literal["cash", "bank", "card", "cheque", "other"]
    reference: str = Field("", max_length=100)
    paid_on: date
    account_id: UUID | None = None  # the cash or bank account it left


class ReturnIn(BaseModel):
    supplier_id: UUID
    warehouse_id: UUID
    lines: list[GoodsLine] = Field(min_length=1, max_length=500)
    reason: Name


def _anywhere(db, ctx, permission: str) -> None:
    if access.allowed_ids(db, ctx, permission, "branch") == set():
        raise AppError(403, "forbidden", "You do not have permission to do this")


def _supplier(db, id: UUID) -> Supplier:
    row = db.get(Supplier, id)
    if row is None:
        raise not_found()
    return row


def _warehouse(db, ctx, id: UUID, permission: str) -> Warehouse:
    warehouse = db.get(Warehouse, id)
    scope = access.Scope("warehouse", id)
    if warehouse is None or not access.can(db, ctx, permission.split(".")[0] + ".view", scope):
        raise not_found()
    access.require(db, ctx, permission, scope)
    return warehouse


def _visible_warehouses(db, ctx) -> set[UUID]:
    allowed = access.allowed_ids(db, ctx, "purchasing.view", "warehouse")
    if allowed is None:
        return set(db.scalars(select(Warehouse.id)))
    if not allowed:
        raise AppError(403, "forbidden", "You do not have permission to do this")
    return set(allowed)


def _next(db, ctx, model, prefix: str) -> str:
    lock(db, f"{ctx.tenant_id}:{prefix}")
    return f"{prefix}-{db.scalar(select(func.count()).select_from(model)) + 1:06d}"


def _audit(db, ctx, action: str, row, **after) -> None:
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action=action, entity_type="purchasing",
                 entity_id=row.id, after=after or None, ip=ctx.ip)


def _value(lines: list) -> Decimal:
    return sum((Decimal(l["quantity"]) * Decimal(l["unit_cost"]) for l in lines), Decimal(0)).quantize(
        Decimal("0.0001"), ROUND_HALF_UP)


def _stored(db, lines: list) -> list[dict]:
    """Lines as kept on a document, with the product's name as it was."""
    return [{"product_id": str(l.product_id), "name": operations._product(db, l.product_id).name,
             "quantity": operations.number(l.quantity), "unit_cost": str(l.unit_cost)} for l in lines]


# --- suppliers ---

def _payable(db, supplier_id: UUID) -> tuple[Decimal, Decimal]:
    """(owed, of which past its due date). Payments and returns settle the oldest invoices first."""
    invoices = db.execute(select(SupplierInvoice.total, SupplierInvoice.due_date).where(
        SupplierInvoice.supplier_id == supplier_id, SupplierInvoice.status.in_(PAYABLE))
        .order_by(SupplierInvoice.due_date)).all()
    settled = sum((db.scalar(select(func.coalesce(func.sum(column), 0)).where(model.supplier_id == supplier_id))
                   for model, column in ((SupplierPayment, SupplierPayment.amount),
                                         (PurchaseReturn, PurchaseReturn.total))), Decimal(0))
    owed = sum((total for total, _ in invoices), Decimal(0)) - settled
    overdue, left = Decimal(0), settled
    for total, due in invoices:
        used = min(left, total)
        left -= used
        if due < date.today():
            overdue += total - used
    return owed, overdue


def _summary(db, ctx, s: Supplier) -> dict:
    owed, overdue = _payable(db, s.id)
    return {"id": s.id, "name": s.name, "contact": s.contact, "email": s.email, "phone": s.phone,
            "address": s.address, "tax_number": s.tax_number, "terms_days": s.terms_days,
            "payment_details": s.payment_details, "archived": s.archived_at is not None,
            "balance": money(db, ctx.tenant_id, owed), "overdue": money(db, ctx.tenant_id, overdue)}


@router.get("/suppliers")
def suppliers(ctx: CurrentCtx, db: Db):
    _anywhere(db, ctx, "suppliers.view")
    return [_summary(db, ctx, s) for s in db.scalars(select(Supplier).order_by(Supplier.name).limit(1000))]


@router.post("/suppliers", status_code=201)
def create_supplier(data: SupplierIn, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "suppliers.create")
    row = Supplier(tenant_id=ctx.tenant_id, **data.model_dump())
    db.add(row)
    db.flush()
    _audit(db, ctx, "supplier.create", row, name=row.name)
    return _summary(db, ctx, row)


@router.put("/suppliers/{id}")
def update_supplier(id: UUID, data: SupplierIn, ctx: CurrentCtx, db: Db):
    row = _supplier(db, id)
    access.require(db, ctx, "suppliers.edit")
    for field, value in data.model_dump().items():
        setattr(row, field, value)
    _audit(db, ctx, "supplier.update", row, **data.model_dump())
    return _summary(db, ctx, row)


@router.put("/suppliers/{id}/products")
def set_price(id: UUID, data: PriceIn, ctx: CurrentCtx, db: Db):
    _supplier(db, id)
    access.require(db, ctx, "suppliers.edit")
    operations._product(db, data.product_id)
    row = db.scalar(select(SupplierProduct).where(SupplierProduct.supplier_id == id,
                                                  SupplierProduct.product_id == data.product_id))
    if row is None:
        row = SupplierProduct(tenant_id=ctx.tenant_id, supplier_id=id, **data.model_dump())
        db.add(row)
    else:
        row.sku, row.price, row.lead_days = data.sku, data.price, data.lead_days
    db.flush()
    _audit(db, ctx, "supplier.price", row, **data.model_dump(mode="json"))
    return {"ok": True}


def _performance(db, supplier_id: UUID) -> dict:
    orders = db.scalars(select(PurchaseOrder).where(PurchaseOrder.supplier_id == supplier_id,
                                                    PurchaseOrder.status.in_((*OPEN, "received")))).all()
    done = [o for o in orders if o.status == "received"]
    ordered = sum((Decimal(l["quantity"]) for o in orders for l in o.lines), Decimal(0))
    arrived = sum((Decimal(l.get("received", "0")) for o in orders for l in o.lines), Decimal(0))
    dated = [o for o in done if o.expected_on]
    return {
        "orders": len(orders),
        "on_time_percent": round(100 * sum(o.completed_at.date() <= o.expected_on for o in dated) / len(dated))
        if dated else None,
        "fill_percent": round(100 * arrived / ordered) if ordered else None,
        "lead_days": round(sum((o.completed_at - o.approved_at).days for o in done) / len(done)) if done else None,
    }


@router.get("/suppliers/{id}")
def supplier(id: UUID, ctx: CurrentCtx, db: Db):
    _anywhere(db, ctx, "suppliers.view")
    row = _supplier(db, id)
    cash = lambda value: money(db, ctx.tenant_id, value)  # noqa: E731
    statement = [
        *[{"kind": "invoice", "on": i.invoice_date, "reference": i.number, "amount": cash(i.total), "at": i.created_at}
          for i in db.scalars(select(SupplierInvoice).where(SupplierInvoice.supplier_id == id,
                                                            SupplierInvoice.status.in_(PAYABLE)))],
        *[{"kind": "payment", "on": p.paid_on, "reference": p.reference, "amount": cash(p.amount), "at": p.created_at}
          for p in db.scalars(select(SupplierPayment).where(SupplierPayment.supplier_id == id))],
        *[{"kind": "return", "on": r.created_at.date(), "reference": r.number, "amount": cash(r.total),
           "at": r.created_at}
          for r in db.scalars(select(PurchaseReturn).where(PurchaseReturn.supplier_id == id))],
    ]
    history = [{"on": g.created_at.date(), "receipt": g.number, "name": l["name"], "quantity": l["quantity"],
                "unit_cost": cash(Decimal(l["unit_cost"]))}
               for g in db.scalars(select(GoodsReceipt).where(GoodsReceipt.supplier_id == id)
                                   .order_by(GoodsReceipt.created_at.desc()).limit(100)) for l in g.lines]
    catalogue = db.scalars(select(SupplierProduct).where(SupplierProduct.supplier_id == id))
    return {**_summary(db, ctx, row), "performance": _performance(db, id),
            "statement": sorted(statement, key=lambda e: e["at"]), "prices": history,
            "products": [{"product_id": p.product_id, "name": operations._product(db, p.product_id).name,
                          "sku": p.sku, "price": cash(p.price), "lead_days": p.lead_days} for p in catalogue]}


# --- orders ---

def _order(db, ctx, o: PurchaseOrder) -> dict:
    return {"id": o.id, "number": o.number, "status": o.status, "supplier_id": o.supplier_id,
            "supplier": db.get(Supplier, o.supplier_id).name, "warehouse_id": o.warehouse_id,
            "warehouse": db.get(Warehouse, o.warehouse_id).name, "expected_on": o.expected_on, "note": o.note,
            "created_at": o.created_at, "lines": o.lines, "total": money(db, ctx.tenant_id, _value(o.lines))}


def _new_order(db, ctx, data: OrderIn) -> PurchaseOrder:
    _warehouse(db, ctx, data.warehouse_id, "purchasing.create")
    _supplier(db, data.supplier_id)
    if len({l.product_id for l in data.lines}) != len(data.lines):
        raise AppError(422, "validation_error", "List each product once")
    prices = {p.product_id: p for p in db.scalars(
        select(SupplierProduct).where(SupplierProduct.supplier_id == data.supplier_id))}
    for line in data.lines:
        if line.unit_cost is None:
            product = operations._product(db, line.product_id)
            known = prices.get(line.product_id)
            line.unit_cost = known.price if known else product.cost or Decimal(0)
    lead = max((prices[l.product_id].lead_days for l in data.lines if l.product_id in prices), default=0)
    row = PurchaseOrder(
        tenant_id=ctx.tenant_id, number=_next(db, ctx, PurchaseOrder, "PO"), supplier_id=data.supplier_id,
        warehouse_id=data.warehouse_id, status="requested", note=data.note, created_by=ctx.user_id,
        expected_on=data.expected_on or (date.today() + timedelta(days=lead) if lead else None),
        lines=[{**line, "received": "0"} for line in _stored(db, data.lines)])
    db.add(row)
    db.flush()
    _audit(db, ctx, "purchase.request", row, number=row.number)
    return row


@router.post("/purchase-orders", status_code=201)
def create_order(data: OrderIn, ctx: CurrentCtx, db: Db):
    return _order(db, ctx, _new_order(db, ctx, data))


@router.post("/purchase-orders/from-suggestions", status_code=201)
def order_suggestions(data: Suggested, ctx: CurrentCtx, db: Db):
    """One order for everything this supplier sells that has fallen to its reorder point."""
    warehouse = _warehouse(db, ctx, data.warehouse_id, "purchasing.create")
    sold = {str(p) for p in db.scalars(select(SupplierProduct.product_id)
                                       .where(SupplierProduct.supplier_id == data.supplier_id))}
    lines = [OrderLine(product_id=level["product_id"], quantity=amount)
             for level in operations._levels(db, warehouse)
             if level["product_id"] in sold and (amount := operations.suggested(level)) is not None]
    if not lines:
        raise AppError(422, "validation_error", "Nothing from this supplier needs ordering")
    return _order(db, ctx, _new_order(db, ctx, OrderIn(supplier_id=data.supplier_id,
                                                       warehouse_id=data.warehouse_id, lines=lines)))


@router.get("/purchase-orders")
def orders(ctx: CurrentCtx, db: Db):
    rows = db.scalars(select(PurchaseOrder).where(PurchaseOrder.warehouse_id.in_(_visible_warehouses(db, ctx)))
                      .order_by(PurchaseOrder.number.desc()).limit(500))
    return [_order(db, ctx, o) for o in rows]


def _locked_order(db, id: UUID) -> PurchaseOrder:
    row = db.get(PurchaseOrder, id, with_for_update=True)
    if row is None:
        raise not_found()
    return row


@router.post("/purchase-orders/{id}/approve")
def approve_order(id: UUID, ctx: CurrentCtx, db: Db):
    row = _locked_order(db, id)
    _warehouse(db, ctx, row.warehouse_id, "purchasing.approve")
    if row.status != "requested":
        raise AppError(409, "not_requested", "This order has already been decided")
    row.status, row.approved_by, row.approved_at = "approved", ctx.user_id, now()
    _audit(db, ctx, "purchase.approve", row)
    return _order(db, ctx, row)


@router.post("/purchase-orders/{id}/cancel")
def cancel_order(id: UUID, ctx: CurrentCtx, db: Db):
    """An untouched order is cancelled; a part-received one is closed short."""
    row = _locked_order(db, id)
    _warehouse(db, ctx, row.warehouse_id, "purchasing.approve")
    if row.status not in ("requested", *OPEN):
        raise AppError(409, "not_open", "This order is already finished")
    row.status = "cancelled"
    _audit(db, ctx, "purchase.cancel", row)
    return _order(db, ctx, row)


# --- receipts and returns ---

@router.post("/goods-receipts", status_code=201)
def receive(data: ReceiptIn, ctx: CurrentCtx, db: Db):
    _warehouse(db, ctx, data.warehouse_id, "inventory.create")
    _supplier(db, data.supplier_id)
    order = None
    if data.order_id:
        order = _locked_order(db, data.order_id)
        if order.supplier_id != data.supplier_id or order.warehouse_id != data.warehouse_id:
            raise AppError(422, "validation_error", "That order is for another supplier or warehouse")
        if order.status not in OPEN:
            raise AppError(409, "not_approved", "Goods are received against an approved order")
        outstanding = {l["product_id"]: Decimal(l["quantity"]) - Decimal(l["received"]) for l in order.lines}
        arriving: dict[str, Decimal] = {}
        for line in data.lines:
            key = str(line.product_id)
            arriving[key] = arriving.get(key, Decimal(0)) + line.quantity
            if key not in outstanding or arriving[key] > outstanding[key]:
                raise AppError(422, "validation_error", "More than the order still expects")
    row = GoodsReceipt(tenant_id=ctx.tenant_id, number=_next(db, ctx, GoodsReceipt, "GRN"),
                       supplier_id=data.supplier_id, order_id=data.order_id, warehouse_id=data.warehouse_id,
                       lines=_stored(db, data.lines), note=data.note, received_by=ctx.user_id)
    db.add(row)
    db.flush()
    for line in data.lines:
        stock.record(db, ctx.tenant_id, ctx.user_id, line.product_id, data.warehouse_id, "receive", line.quantity,
                     f"{row.number} from supplier", source=("goods_receipt", row.id), unit_cost=line.unit_cost,
                     batch=line.batch, expiry=line.expiry, serials=line.serials)
    if order:
        lines = [{**l, "received": operations.number(Decimal(l["received"]) + arriving.get(l["product_id"], 0))}
                 for l in order.lines]
        order.lines = lines
        complete = all(Decimal(l["received"]) >= Decimal(l["quantity"]) for l in lines)
        order.status = "received" if complete else "part_received"
        order.completed_at = now() if complete else None
    _audit(db, ctx, "goods.receive", row, number=row.number)
    return {"id": row.id, "number": row.number}


@router.get("/goods-receipts")
def receipts(ctx: CurrentCtx, db: Db):
    rows = db.scalars(select(GoodsReceipt).where(GoodsReceipt.warehouse_id.in_(_visible_warehouses(db, ctx)))
                      .order_by(GoodsReceipt.number.desc()).limit(500))
    return [{"id": g.id, "number": g.number, "supplier": db.get(Supplier, g.supplier_id).name,
             "warehouse": db.get(Warehouse, g.warehouse_id).name, "at": g.created_at, "lines": g.lines,
             "order": g.order_id and db.get(PurchaseOrder, g.order_id).number} for g in rows]


@router.post("/purchase-returns", status_code=201)
def send_back(data: ReturnIn, ctx: CurrentCtx, db: Db):
    _warehouse(db, ctx, data.warehouse_id, "inventory.edit")
    _supplier(db, data.supplier_id)
    lines = _stored(db, data.lines)
    row = PurchaseReturn(tenant_id=ctx.tenant_id, number=_next(db, ctx, PurchaseReturn, "DN"),
                         supplier_id=data.supplier_id, warehouse_id=data.warehouse_id, lines=lines,
                         total=_value(lines), reason=data.reason, made_by=ctx.user_id)
    db.add(row)
    db.flush()
    for line in data.lines:
        stock.record(db, ctx.tenant_id, ctx.user_id, line.product_id, data.warehouse_id, "purchase_return",
                     line.quantity, f"{row.number}: {data.reason}", source=("purchase_return", row.id),
                     unit_cost=line.unit_cost, batch=line.batch)
    _audit(db, ctx, "goods.return", row, number=row.number)
    return {"id": row.id, "number": row.number, "total": money(db, ctx.tenant_id, row.total)}


# --- invoices and payments ---

def _differences(db, data: InvoiceIn, order: PurchaseOrder | None) -> list[str]:
    """Three-way match: what was billed against what was ordered and what arrived."""
    out = []
    billed = _value([{"quantity": str(l.quantity), "unit_cost": str(l.unit_cost)} for l in data.lines]) + data.tax
    if billed != data.total:
        out.append(f"Lines and tax come to {billed.normalize():f}, the invoice says {data.total.normalize():f}")
    if order is None:
        return out
    ordered = {l["product_id"]: l for l in order.lines}
    earlier: dict[str, Decimal] = {}
    for lines in db.scalars(select(SupplierInvoice.lines).where(SupplierInvoice.order_id == order.id,
                                                                SupplierInvoice.status.in_(PAYABLE))):
        for l in lines:
            earlier[l["product_id"]] = earlier.get(l["product_id"], Decimal(0)) + Decimal(l["quantity"])
    for line in data.lines:
        key, name = str(line.product_id), operations._product(db, line.product_id).name
        if key not in ordered:
            out.append(f"{name} was not ordered")
            continue
        unbilled = Decimal(ordered[key]["received"]) - earlier.get(key, Decimal(0))
        if line.quantity > unbilled:
            out.append(f"{name}: billed {operations.number(line.quantity)}, only {operations.number(unbilled)} "
                       "received and not yet billed")
        if line.unit_cost != Decimal(ordered[key]["unit_cost"]):
            out.append(f"{name}: billed at {line.unit_cost.normalize():f}, ordered at "
                       f"{Decimal(ordered[key]['unit_cost']).normalize():f}")
    return out


def _invoice(db, ctx, i: SupplierInvoice) -> dict:
    return {"id": i.id, "number": i.number, "supplier_id": i.supplier_id,
            "supplier": db.get(Supplier, i.supplier_id).name, "invoice_date": i.invoice_date,
            "due_date": i.due_date, "total": money(db, ctx.tenant_id, i.total), "status": i.status,
            "differences": i.differences, "order": i.order_id and db.get(PurchaseOrder, i.order_id).number}


@router.post("/supplier-invoices", status_code=201)
def capture(data: InvoiceIn, ctx: CurrentCtx, db: Db):
    _anywhere(db, ctx, "purchasing.create")
    supplier = _supplier(db, data.supplier_id)
    order = None
    if data.order_id:
        order = _locked_order(db, data.order_id)
        if order.supplier_id != data.supplier_id:
            raise AppError(422, "validation_error", "That order is for another supplier")
        _warehouse(db, ctx, order.warehouse_id, "purchasing.create")
    lock(db, f"{supplier.id}:{data.number}")
    if db.scalar(select(SupplierInvoice.id).where(SupplierInvoice.supplier_id == supplier.id,
                                                  SupplierInvoice.number == data.number)):
        raise AppError(409, "duplicate_invoice", "This invoice has already been entered")
    differences = _differences(db, data, order)
    row = SupplierInvoice(
        tenant_id=ctx.tenant_id, supplier_id=supplier.id, order_id=data.order_id, number=data.number,
        invoice_date=data.invoice_date, due_date=data.invoice_date + timedelta(days=supplier.terms_days),
        lines=_stored(db, data.lines), total=data.total, differences=differences,
        status="mismatch" if differences else "matched" if order else "unmatched")
    db.add(row)
    db.flush()
    _audit(db, ctx, "invoice.capture", row, number=row.number, status=row.status)
    return _invoice(db, ctx, row)


@router.get("/supplier-invoices")
def invoices(ctx: CurrentCtx, db: Db):
    _anywhere(db, ctx, "purchasing.view")
    rows = db.scalars(select(SupplierInvoice).order_by(SupplierInvoice.invoice_date.desc()).limit(500))
    return [_invoice(db, ctx, i) for i in rows]


@router.post("/supplier-invoices/{id}/approve")
def approve_invoice(id: UUID, ctx: CurrentCtx, db: Db):
    row = db.get(SupplierInvoice, id, with_for_update=True)
    if row is None:
        raise not_found()
    _anywhere(db, ctx, "purchasing.approve")
    if row.status in PAYABLE:
        raise AppError(409, "already_payable", "This invoice is already accepted for payment")
    row.status, row.approved_by = "approved", ctx.user_id
    _audit(db, ctx, "invoice.approve", row, differences=row.differences)
    return _invoice(db, ctx, row)


@router.post("/supplier-payments", status_code=201)
def pay(data: PaymentOut, ctx: CurrentCtx, db: Db):
    _anywhere(db, ctx, "purchasing.approve")
    _supplier(db, data.supplier_id)
    finance.check_open(db, data.paid_on)
    if data.account_id and db.get(MoneyAccount, data.account_id) is None:
        raise not_found()
    row = SupplierPayment(tenant_id=ctx.tenant_id, made_by=ctx.user_id, **data.model_dump())
    db.add(row)
    db.flush()
    _audit(db, ctx, "supplier.payment", row, amount=str(data.amount), method=data.method)
    return {"id": row.id}
