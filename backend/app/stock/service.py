from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.catalog.models import BundleComponent, Product
from app.catalog.schemas import BUNDLES
from app.core.errors import AppError, not_found
from app.org.models import Warehouse
from app.settings_ import registry
from app.stock.models import StockMovement

registry.define("inventory.allow_negative", bool, False, ["tenant"])

# which way each kind moves stock; adjust keeps the sign it is given
DIRECTION = {"receive": 1, "return": 1, "damage": -1, "write_off": -1, "sell": -1, "adjust": 0}


def on_hand(db: Session, product_id: UUID, warehouse_id: UUID) -> Decimal:
    return db.scalar(select(func.coalesce(func.sum(StockMovement.quantity), 0)).where(
        StockMovement.product_id == product_id, StockMovement.warehouse_id == warehouse_id))


def record(db: Session, tenant_id: UUID, actor_id: UUID, product_id: UUID, warehouse_id: UUID, kind: str,
           quantity: Decimal, reason: str, source: tuple[str, UUID] | None = None,
           allow_negative: bool = False) -> StockMovement:
    """Append one movement. Permission is the caller's job."""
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
    row = StockMovement(tenant_id=tenant_id, product_id=product_id, warehouse_id=warehouse_id, kind=kind,
                        quantity=signed, reason=reason, actor_id=actor_id,
                        source_type=source[0] if source else None, source_id=source[1] if source else None)
    db.add(row)
    db.flush()
    audit.record(db, tenant_id=tenant_id, actor_id=actor_id, action=f"stock.{kind}", entity_type="stock_movement",
                 entity_id=row.id, after={"product_id": product_id, "warehouse_id": warehouse_id,
                                          "quantity": str(signed), "reason": reason})
    return row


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
