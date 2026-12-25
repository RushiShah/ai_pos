"""Changes the assistant may propose. Nothing happens until someone allowed to do it approves it."""
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.access import service as access
from app.catalog import service as catalog
from app.core.errors import AppError
from app.payments.service import money
from app.purchasing import router as purchasing


class SetPrice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_id: UUID
    price: Decimal = Field(ge=0, max_digits=15, decimal_places=4)


class Order(BaseModel):
    model_config = ConfigDict(extra="forbid")
    supplier_id: UUID
    warehouse_id: UUID


def _price_preview(db, ctx, data: SetPrice) -> str:
    product = catalog.get(db, data.product_id)
    return (f"Change the price of {product.name} from {money(db, ctx.tenant_id, product.price)} "
            f"to {money(db, ctx.tenant_id, data.price)}")


def _price(db, ctx, data: SetPrice) -> str:
    catalog.patch(db, ctx, data.product_id, {"price": str(data.price)})
    return "Price changed"


def _order_preview(db, ctx, data: Order) -> str:
    supplier = purchasing._supplier(db, data.supplier_id)
    return f"Raise a purchase order to {supplier.name} for everything of theirs at or below its reorder point"


def _purchase(db, ctx, data: Order) -> str:
    order = purchasing.order_suggestions(purchasing.Suggested(**data.model_dump()), ctx, db)
    return f"Purchase order {order['number']} created, waiting for approval"


KINDS = {"set_price": (SetPrice, "products.edit", _price_preview, _price),
         "purchase_order": (Order, "purchasing.create", _order_preview, _purchase)}


def parse(db, ctx, kind: str, payload: dict):
    model, permission, preview, execute = KINDS[kind]
    allowed = access.allowed_ids(db, ctx, permission, "branch")
    if allowed is not None and not allowed:
        raise AppError(403, "forbidden", "You do not have permission to do this")
    try:
        data = model.model_validate(payload)
    except ValidationError as e:
        raise AppError(422, "validation_error", "; ".join(x["msg"] for x in e.errors())) from None
    return data, preview, execute
