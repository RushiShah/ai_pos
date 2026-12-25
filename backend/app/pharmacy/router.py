"""Restricted goods and recalls. This records what was checked; it does not make a business compliant."""
from datetime import date
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.access import service as access
from app.auth.deps import CurrentCtx, Db
from app.auth.schemas import Name
from app.catalog.models import Product
from app.core.errors import not_found
from app.core.model import now
from app.core.sheets import csv_response
from app.finance import service as finance
from app.modules import billing, common
from app.modules.router import requires_module
from app.org.models import Warehouse
from app.pharmacy.models import Recall, Restriction
from app.returns.service import warehouse_for
from app.sales.models import Sale, SaleLine
from app.stock import service as stock
from app.stock.models import Batch, StockMovement
from app.users.models import User

router = APIRouter(prefix="/pharmacy", tags=["pharmacy"], dependencies=[requires_module("pharmacy")])


class RestrictionIn(BaseModel):
    min_age: int = Field(0, ge=0, le=99)
    prescription_required: bool = False


class RecallIn(BaseModel):
    batch_id: UUID
    reason: Name


def restrictions(db: Session) -> list[dict]:
    return [{"product_id": str(r.product_id), "min_age": r.min_age, "prescription_required": r.prescription_required}
            for r in db.scalars(select(Restriction).order_by(Restriction.created_at))]


@router.get("/restrictions")
def listed(ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "products.view")
    return [{**r, "name": db.get(Product, UUID(r["product_id"])).name} for r in restrictions(db)]


@router.put("/restrictions/{product_id}")
def restrict(product_id: UUID, data: RestrictionIn, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "products.edit")
    if db.get(Product, product_id) is None:
        raise not_found()
    row = db.scalar(select(Restriction).where(Restriction.product_id == product_id))
    if row is None:
        row = Restriction(tenant_id=ctx.tenant_id, product_id=product_id)
        db.add(row)
    row.min_age, row.prescription_required = data.min_age, data.prescription_required
    db.flush()
    common.record(db, ctx, "restriction.set", "product", product_id, **data.model_dump())
    return {"ok": True}


@router.delete("/restrictions/{product_id}", status_code=204)
def unrestrict(product_id: UUID, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "products.edit")
    row = db.scalar(select(Restriction).where(Restriction.product_id == product_id))
    if row is None:
        raise not_found()
    db.delete(row)
    common.record(db, ctx, "restriction.remove", "product", product_id)


def _recall(db: Session, r: Recall) -> dict:
    batch = db.get(Batch, r.batch_id)
    sales = db.scalar(select(func.count(func.distinct(StockMovement.source_id))).where(
        StockMovement.batch_id == batch.id, StockMovement.kind == "sell"))
    return {"id": r.id, "batch_id": batch.id, "code": batch.code, "product": db.get(Product, batch.product_id).name,
            "reason": r.reason, "at": r.created_at, "by": db.get(User, r.recalled_by).name, "sales": sales,
            "closed_at": r.closed_at}


@router.get("/recalls")
def recalls(ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "inventory.view")
    return [_recall(db, r) for r in db.scalars(select(Recall).order_by(Recall.created_at.desc()))]


@router.post("/recalls", status_code=201)
def recall(data: RecallIn, ctx: CurrentCtx, db: Db):
    """Stops the batch being picked and moves what is on the shelves into quarantine."""
    access.require(db, ctx, "inventory.approve")
    batch = db.get(Batch, data.batch_id)
    if batch is None:
        raise not_found()
    common.lock(db, f"recall:{batch.id}")
    if db.scalar(select(Recall.id).where(Recall.batch_id == batch.id)):
        raise common.conflict("This batch is already recalled")
    row = Recall(tenant_id=ctx.tenant_id, batch_id=batch.id, reason=data.reason, recalled_by=ctx.user_id)
    db.add(row)
    db.flush()
    held = db.execute(select(Warehouse.id, Warehouse.branch_id, func.sum(StockMovement.quantity))
                      .join(StockMovement, StockMovement.warehouse_id == Warehouse.id)
                      .where(StockMovement.batch_id == batch.id, Warehouse.purpose == "sellable")
                      .group_by(Warehouse.id, Warehouse.branch_id)
                      .having(func.sum(StockMovement.quantity) > 0)).all()
    moved = Decimal(0)
    for warehouse_id, branch_id, quantity in held:
        aside = warehouse_for(db, ctx.tenant_id, branch_id, "quarantine")
        for kind, where in (("transfer_out", warehouse_id), ("transfer_in", aside.id)):
            stock.record(db, ctx.tenant_id, ctx.user_id, batch.product_id, where, kind, quantity,
                         f"Recall: {data.reason}", source=("recall", row.id), batch_id=batch.id)
        moved += quantity
    common.record(db, ctx, "batch.recall", "batch", batch.id, reason=data.reason, moved=str(moved))
    return {**_recall(db, row), "moved": billing.plain(moved)}


@router.post("/recalls/{id}/close")
def close(id: UUID, ctx: CurrentCtx, db: Db):
    """The recall has been dealt with. The batch stays barred from sale."""
    access.require(db, ctx, "inventory.approve")
    row = db.get(Recall, id, with_for_update=True)
    if row is None:
        raise not_found()
    row.closed_at = row.closed_at or now()
    common.record(db, ctx, "recall.close", "batch", row.batch_id)
    return _recall(db, row)


@router.get("/register")
def register(ctx: CurrentCtx, db: Db, start: date, end: date, format: str = "json"):
    """Every sale of a restricted product, with what was checked and by whom."""
    access.require(db, ctx, "sales.approve" if format == "json" else "sales.export")
    low, high = finance.span(db, ctx.tenant_id, start, end)
    restricted = {r.product_id for r in db.scalars(select(Restriction))}
    rows = []
    for sale in db.scalars(select(Sale).where(
            Sale.sold_at >= low, Sale.sold_at < high,
            select(SaleLine.id).where(SaleLine.sale_id == Sale.id, SaleLine.product_id.in_(restricted)).exists())
            .order_by(Sale.sold_at)):
        checks = {c["line"]: c for c in sale.payload.get("checks", [])}
        for n, line in enumerate(sale.payload["lines"]):
            if UUID(line["product_id"]) not in restricted:
                continue
            check = checks.get(n)
            by = check and db.get(User, UUID(check["confirmed_by"]))
            rows.append({"sold_at": sale.sold_at.isoformat(), "number": sale.number, "product": line["name"],
                         "quantity": line["quantity"], "customer": (sale.payload["customer"] or {}).get("name", ""),
                         "reference": check["reference"] if check else "", "confirmed_by": by.name if by else "",
                         "cashier": db.get(User, sale.cashier_id).name})
    if format == "csv":
        keys = ["sold_at", "number", "product", "quantity", "customer", "reference", "confirmed_by", "cashier"]
        return csv_response(f"restricted-{start}-{end}", [keys, *([r[k] for k in keys] for r in rows)])
    return rows
