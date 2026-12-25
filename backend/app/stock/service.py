from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.catalog.models import BundleComponent, Product
from app.catalog.schemas import BUNDLES
from app.core.errors import AppError, not_found
from app.org.models import Warehouse
from app.pharmacy.models import Recall
from app.settings_ import registry, service as settings
from app.stock.models import Batch, StockMovement

registry.define("inventory.allow_negative", bool, False, ["tenant"])

# which way each kind moves stock; adjust keeps the sign it is given
DIRECTION = {"receive": 1, "return": 1, "damage": -1, "write_off": -1, "sell": -1, "adjust": 0, "count": 0,
             "transfer_in": 1, "transfer_out": -1, "purchase_return": -1}


def _costing(db, ctx, value: str) -> None:
    if value not in ("average", "fifo", "specific"):
        raise AppError(422, "validation_error",
                       "Stock is valued by average cost, first in first out, or serial by serial")


registry.define("inventory.costing_method", str, "average", ["tenant"], check=_costing)


def on_hand(db: Session, product_id: UUID, warehouse_id: UUID) -> Decimal:
    return db.scalar(select(func.coalesce(func.sum(StockMovement.quantity), 0)).where(
        StockMovement.product_id == product_id, StockMovement.warehouse_id == warehouse_id))


def batch_on_hand(db: Session, batch_id: UUID, warehouse_id: UUID) -> Decimal:
    return db.scalar(select(func.coalesce(func.sum(StockMovement.quantity), 0)).where(
        StockMovement.batch_id == batch_id, StockMovement.warehouse_id == warehouse_id))


def find_batch(db: Session, product_id: UUID, code: str) -> Batch | None:
    return db.scalar(select(Batch).where(Batch.product_id == product_id, Batch.code == code.strip()))


def _batch(db: Session, tenant_id, product_id: UUID, code: str, expiry: date | None = None) -> Batch:
    found = find_batch(db, product_id, code)
    if found:
        return found
    row = Batch(tenant_id=tenant_id, product_id=product_id, code=code.strip(), expiry=expiry)
    db.add(row)
    db.flush()
    return row


def _first_expiry(db: Session, product_id: UUID, warehouse_id: UUID, quantity: Decimal) -> list:
    """(batch id or None, quantity) to take, soonest expiry first. Expired batches are left where they are."""
    rows = db.execute(select(Batch.id, func.sum(StockMovement.quantity))
                      .join(StockMovement, StockMovement.batch_id == Batch.id)
                      .where(Batch.product_id == product_id, StockMovement.warehouse_id == warehouse_id,
                             or_(Batch.expiry.is_(None), Batch.expiry >= date.today()),
                             Batch.id.not_in(select(Recall.batch_id)))
                      .group_by(Batch.id, Batch.expiry).having(func.sum(StockMovement.quantity) > 0)
                      .order_by(Batch.expiry.asc().nulls_last(), Batch.id))
    taken, left = [], quantity
    for batch_id, held in rows:
        part = min(held, left)
        taken.append((batch_id, part))
        left -= part
        if not left:
            return taken
    return [*taken, (None, left)]


def _average_in(db: Session, product: Product, quantity: Decimal, unit_cost: Decimal) -> None:
    """Keep the product's cost as the weighted average of what is in stock."""
    held = db.scalar(select(func.coalesce(func.sum(StockMovement.quantity), 0))
                     .where(StockMovement.product_id == product.id))
    if held <= 0 or product.cost is None:
        product.cost = unit_cost
    else:
        product.cost = ((product.cost * held + unit_cost * quantity) / (held + quantity)).quantize(Decimal("0.0001"))


def receipt_cost(db: Session, batch_id: UUID) -> Decimal | None:
    """What was paid for this batch or serial when it last arrived from a supplier."""
    return db.scalar(select(StockMovement.unit_cost).where(
        StockMovement.batch_id == batch_id, StockMovement.kind == "receive").order_by(StockMovement.id.desc()).limit(1))


def record(db: Session, tenant_id: UUID, actor_id: UUID, product_id: UUID, warehouse_id: UUID, kind: str,
           quantity: Decimal, reason: str, source: tuple[str, UUID] | None = None,
           allow_negative: bool = False, unit_cost: Decimal | None = None, batch: str | None = None,
           expiry: date | None = None, serials: list[str] | None = None, batch_id: UUID | None = None,
           pick: bool = True) -> StockMovement:
    """Append a movement (one per batch it touches). Permission is the caller's job.

    `pick=False` takes goods without choosing a batch for them.
    """
    direction = DIRECTION[kind]
    signed = quantity if not direction else quantity * direction
    if signed == 0 or (direction and quantity < 0):
        raise AppError(422, "validation_error", "Enter a quantity greater than zero")
    product = db.get(Product, product_id)
    warehouse = db.get(Warehouse, warehouse_id)
    if product is None or warehouse is None or warehouse.archived_at:
        raise not_found()
    if (not product.track_stock or product.type in BUNDLES
            or db.scalar(select(Product.id).where(Product.parent_id == product_id).limit(1))):
        raise AppError(422, "validation_error", "Stock is not kept for this product")
    if signed < 0 and not allow_negative:
        # one withdrawal at a time per product and warehouse, held until commit
        db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
                   {"k": f"{product_id}:{warehouse_id}"})
        if on_hand(db, product_id, warehouse_id) + signed < 0:
            raise AppError(409, "not_enough_stock", f"Not enough stock of {product.name}")

    if kind == "receive" and unit_cost is not None:
        db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"cost:{product_id}"})
        _average_in(db, product, signed, unit_cost)

    parts: list[tuple[UUID | None, Decimal]] = [(batch_id, signed)]
    if batch_id is None and serials:
        if len(set(serials)) != len(serials) or len(serials) != abs(signed):
            raise AppError(422, "validation_error", "Give one serial number for each unit")
        parts = []
        for serial in serials:
            if signed > 0:
                found = _batch(db, tenant_id, product_id, serial)
                if kind == "receive" and batch_on_hand(db, found.id, warehouse_id) > 0:
                    raise AppError(409, "serial_in_stock", f"Serial {serial} is already in stock")
            else:
                found = find_batch(db, product_id, serial)
                if not found or batch_on_hand(db, found.id, warehouse_id) <= 0:
                    raise AppError(422, "validation_error", f"Serial {serial} is not in stock")
            parts.append((found.id, Decimal(1 if signed > 0 else -1)))
    elif batch_id is None and product.tracking == "serial" and kind == "receive":
        raise AppError(422, "validation_error", "Give one serial number for each unit")
    elif batch_id is None and batch:
        found = _batch(db, tenant_id, product_id, batch, expiry) if signed > 0 else find_batch(db, product_id, batch)
        if not found:
            raise AppError(422, "validation_error", f"There is no batch {batch}")
        parts = [(found.id, signed)]
    elif batch_id is None and signed < 0 and product.tracking == "batch" and pick:
        parts = [(found, -part) for found, part in _first_expiry(db, product_id, warehouse_id, -signed)]

    # specific identification: a serial item leaves, or comes back, at what that very unit cost
    own = {}
    if unit_cost is None and product.tracking == "serial" and settings.get(db, "inventory.costing_method") == "specific":
        own = {found: receipt_cost(db, found) for found, _ in parts if found}
    rows = [StockMovement(tenant_id=tenant_id, product_id=product_id, warehouse_id=warehouse_id, kind=kind,
                          quantity=part, reason=reason, actor_id=actor_id, batch_id=found,
                          unit_cost=unit_cost if unit_cost is not None
                          else own[found] if own.get(found) is not None else product.cost,
                          source_type=source[0] if source else None, source_id=source[1] if source else None)
            for found, part in parts]
    db.add_all(rows)
    db.flush()
    audit.record(db, tenant_id=tenant_id, actor_id=actor_id, action=f"stock.{kind}", entity_type="stock_movement",
                 entity_id=rows[0].id, after={"product_id": product_id, "warehouse_id": warehouse_id,
                                              "quantity": str(signed), "reason": reason})
    return rows[0]


def available(db: Session, product: Product, warehouse_id: UUID) -> Decimal | None:
    """How many could be sold from a warehouse; None when nothing limits it.

    A bundle is limited by every fixed component and by each choice group taken together.
    """
    if product.type not in BUNDLES:
        return on_hand(db, product.id, warehouse_id) if product.track_stock else None
    limits, groups = [], {}
    for part in db.scalars(select(BundleComponent).where(BundleComponent.bundle_id == product.id)):
        stock = available(db, db.get(Product, part.product_id), warehouse_id)
        sets = None if stock is None else max(stock // part.quantity, Decimal(0))
        if part.group_name:
            groups.setdefault(part.group_name, []).append(sets)
        elif sets is not None:
            limits.append(sets)
    for choices in groups.values():
        if None not in choices:
            limits.append(sum(choices))
    return min(limits) if limits else None
