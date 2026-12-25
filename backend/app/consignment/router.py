"""Goods on the shelf that stay the supplier's until sold. Each settlement turns what sold into an invoice."""
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.access import service as access
from app.auth.deps import CurrentCtx, Db
from app.catalog.models import Product
from app.consignment.models import Settlement
from app.core.errors import not_found
from app.core.model import now
from app.modules import billing, common
from app.payments import service as payments
from app.purchasing.models import Supplier, SupplierInvoice, SupplierProduct
from app.stock.models import StockMovement

router = APIRouter(prefix="/consignment", tags=["consignment"])


class Consign(BaseModel):
    supplier_id: UUID | None  # none: the business owns it again from now on


class Settle(BaseModel):
    supplier_id: UUID


def _supplier(db: Session, id: UUID) -> Supplier:
    row = db.get(Supplier, id)
    if row is None:
        raise not_found()
    return row


@router.put("/products/{id}")
def consign(id: UUID, data: Consign, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "purchasing.approve")
    product = db.get(Product, id)
    if product is None:
        raise not_found()
    if data.supplier_id:
        _supplier(db, data.supplier_id)
    product.consignment_supplier_id = data.supplier_id
    db.flush()
    common.record(db, ctx, "consignment.set", "product", id, supplier_id=str(data.supplier_id or ""))
    return {"ok": True}


def _due(db: Session, supplier_id: UUID, until) -> tuple[list[dict], Decimal]:
    """What sold, less what came back, since the last settlement, at the agreed price."""
    since = db.scalar(select(func.max(Settlement.through)).where(Settlement.supplier_id == supplier_id))
    agreed = dict(db.execute(select(SupplierProduct.product_id, SupplierProduct.price)
                             .where(SupplierProduct.supplier_id == supplier_id)).all())
    query = select(Product, -func.sum(StockMovement.quantity)).join(
        StockMovement, StockMovement.product_id == Product.id).where(
        Product.consignment_supplier_id == supplier_id, StockMovement.kind.in_(("sell", "return")),
        StockMovement.created_at <= until).group_by(Product.id).order_by(Product.name)
    if since:
        query = query.where(StockMovement.created_at > since)
    lines, total = [], Decimal(0)
    for product, quantity in db.execute(query):
        price = agreed.get(product.id, product.cost or Decimal(0))
        amount = (quantity * price).quantize(Decimal("0.0001"), ROUND_HALF_UP)
        if quantity:
            lines.append({"product_id": str(product.id), "name": product.name, "quantity": billing.plain(quantity),
                          "unit_cost": f"{price:.4f}"})
            total += amount
    return lines, total


@router.get("/statement")
def statement(supplier_id: UUID, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "purchasing.view")
    _supplier(db, supplier_id)
    lines, total = _due(db, supplier_id, now())
    return {"lines": lines, "total": payments.money(db, ctx.tenant_id, total)}


@router.post("/settle", status_code=201)
def settle(data: Settle, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "purchasing.approve")
    supplier = _supplier(db, data.supplier_id)
    common.lock(db, f"consign:{ctx.tenant_id}")  # nothing is invoiced twice
    until = now()
    lines, total = _due(db, supplier.id, until)
    if total <= 0:
        raise common.invalid("Nothing new has sold")
    count = db.scalar(select(func.count(Settlement.id))) + 1
    invoice = SupplierInvoice(tenant_id=ctx.tenant_id, supplier_id=supplier.id, number=f"CONS-{count:06d}",
                              invoice_date=date.today(), due_date=date.today() + timedelta(days=supplier.terms_days),
                              lines=lines, total=total, status="approved", differences=[], approved_by=ctx.user_id)
    db.add(invoice)
    db.flush()
    db.add(Settlement(tenant_id=ctx.tenant_id, supplier_id=supplier.id, through=until, invoice_id=invoice.id))
    common.record(db, ctx, "consignment.settle", "supplier", supplier.id, total=str(total))
    return {"id": invoice.id, "number": invoice.number, "total": payments.money(db, ctx.tenant_id, total),
            "due_date": invoice.due_date, "lines": lines}
