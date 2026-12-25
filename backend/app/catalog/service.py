import base64
import binascii
from decimal import Decimal
from uuid import UUID

from fastapi.encoders import jsonable_encoder
from pydantic import ValidationError
from sqlalchemy import delete, exists, func, or_, select
from sqlalchemy.orm import Session

from app.subscriptions import service as subscriptions
from app.access import service as access
from app.audit import service as audit
from app.catalog import schemas
from app.catalog.models import Barcode, Brand, BundleComponent, Category, Product, Unit
from app.core.context import Ctx
from app.core.errors import AppError, not_found
from app.core.model import now
from app.org.models import Branch
from app.providers import storage
from app.tax import service as tax

PLAIN = ("name", "description", "type", "sku", "internal_ref", "category_id", "brand_id", "unit_id",
         "tax_category_id", "parent_id", "tags", "attributes", "price", "cost", "min_price", "max_price",
         "track_stock", "unavailable_branch_ids", "quick_key", "returnable", "tracking")


def forbidden():
    return AppError(403, "forbidden", "You do not have permission to do this")


def require_view(db: Session, ctx: Ctx) -> None:
    """The catalog is business-wide, so holding the permission anywhere is enough to read it."""
    if access.allowed_ids(db, ctx, "products.view", "branch") == set():
        raise forbidden()


def sees_cost(db: Session, ctx: Ctx) -> bool:
    return access.allowed_ids(db, ctx, "costs.view", "branch") != set()


def _invalid(message: str) -> AppError:
    return AppError(422, "validation_error", message)


def get(db: Session, id: UUID) -> Product:
    row = db.get(Product, id)
    if row is None:
        raise not_found()
    return row


def _json(value):
    """What jsonable_encoder would do for a product, several times faster: decimals become strings, never floats."""
    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    if isinstance(value, dict):
        return {k: _json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json(v) for v in value]
    if isinstance(value, (Decimal, UUID)):
        return str(value)
    return jsonable_encoder(value)


def describe(db: Session, products: list[Product], with_cost: bool) -> list[dict]:
    ids = [p.id for p in products]
    barcodes, components = {}, {}
    for b in db.scalars(select(Barcode).where(Barcode.product_id.in_(ids)).order_by(Barcode.id)):
        barcodes.setdefault(b.product_id, []).append(b.code)
    for c in db.scalars(select(BundleComponent).where(BundleComponent.bundle_id.in_(ids))
                        .order_by(BundleComponent.id)):
        components.setdefault(c.bundle_id, []).append(
            {"product_id": c.product_id, "quantity": c.quantity, "group": c.group_name})
    parents = set(db.scalars(select(Product.parent_id).where(Product.parent_id.in_(ids))))
    out = []
    for p in products:
        row = {k: getattr(p, k) for k in ("id", *PLAIN)}
        row |= {"barcodes": barcodes.get(p.id, []), "components": components.get(p.id, []),
                "has_variants": p.id in parents, "has_image": p.image_type is not None,
                "archived": p.archived_at is not None}
        if not with_cost:
            del row["cost"]
        # decimals become strings, never floats
        out.append(_json(row))
    return out


def search(db: Session, text: str, category_id: UUID | None, archived: bool, limit: int, offset: int):
    query = select(Product).where(Product.archived_at.is_not(None) if archived else Product.archived_at.is_(None))
    if category_id:
        query = query.where(Product.category_id == category_id)
    if text:
        query = query.where(or_(
            Product.name.icontains(text, autoescape=True), Product.sku.icontains(text, autoescape=True),
            exists().where(Barcode.product_id == Product.id, Barcode.code == text)))
    return db.scalars(query.order_by(Product.name, Product.id).limit(limit).offset(offset)).all()


def _check_references(db: Session, data: schemas.ProductIn, product_id: UUID | None) -> None:
    for model, value in ((Category, data.category_id), (Brand, data.brand_id), (Unit, data.unit_id)):
        if value and db.get(model, value) is None:
            raise not_found()
    if data.tax_category_id:
        tax.require_category(db, data.tax_category_id)
    for branch_id in data.unavailable_branch_ids:
        if db.get(Branch, branch_id) is None:
            raise not_found()
    if data.parent_id:
        parent = get(db, data.parent_id)
        has_children = product_id and db.scalar(select(Product.id).where(Product.parent_id == product_id).limit(1))
        if parent.parent_id or parent.id == product_id or has_children:
            raise _invalid("Variants cannot have variants of their own")
    for part in data.components:
        child = get(db, part.product_id)
        if child.id == product_id or child.type in schemas.BUNDLES:
            raise _invalid("A bundle cannot contain itself or another bundle")
        if db.scalar(select(Product.id).where(Product.parent_id == child.id).limit(1)):
            raise _invalid(f"{child.name} has variants. Put one of the variants in the bundle.")


def _check_unique(db: Session, data: schemas.ProductIn, product_id: UUID | None) -> None:
    other = Product.id != (product_id or UUID(int=0))
    if data.sku and db.scalar(select(Product.id).where(func.lower(Product.sku) == data.sku.lower(), other)):
        raise AppError(409, "sku_taken", f"SKU {data.sku} is already used")
    taken = data.barcodes and db.scalar(select(Barcode.code).where(
        Barcode.code.in_(data.barcodes), Barcode.product_id != (product_id or UUID(int=0))).limit(1))
    if taken:
        raise AppError(409, "barcode_taken", f"Barcode {taken} is already used")


def save(db: Session, ctx: Ctx, data: schemas.ProductIn, product: Product | None = None) -> Product:
    """Create or replace a product. The caller has checked permission."""
    product_id = product.id if product else None
    _check_references(db, data, product_id)
    _check_unique(db, data, product_id)
    before = describe(db, [product], True)[0] if product else None
    if product is None:
        product = Product(tenant_id=ctx.tenant_id)
        db.add(product)
    for field in PLAIN:
        setattr(product, field, getattr(data, field))
    db.flush()
    db.execute(delete(Barcode).where(Barcode.product_id == product.id))
    db.execute(delete(BundleComponent).where(BundleComponent.bundle_id == product.id))
    db.add_all(Barcode(tenant_id=ctx.tenant_id, product_id=product.id, code=c) for c in data.barcodes)
    db.add_all(BundleComponent(tenant_id=ctx.tenant_id, bundle_id=product.id, product_id=c.product_id,
                               quantity=c.quantity, group_name=c.group) for c in data.components)
    db.flush()
    db.refresh(product)
    record(db, ctx, "update" if before else "create", product.id, before, describe(db, [product], True)[0])
    return product


def record(db, ctx, verb, id, before=None, after=None, entity="product"):
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action=f"{entity}.{verb}", entity_type=entity,
                 entity_id=id, before=before, after=after, ip=ctx.ip)


def patch(db: Session, ctx: Ctx, id: UUID, changes: dict) -> Product:
    access.require(db, ctx, "products.edit")
    product = get(db, id)
    if "cost" in changes and not sees_cost(db, ctx):
        raise forbidden()
    current = describe(db, [product], True)[0]
    merged = {k: current[k] for k in (*PLAIN, "barcodes", "components")} | changes
    merged["type"] = current["type"]  # changing type would strand components and stock
    try:
        data = schemas.ProductIn.model_validate(merged)
    except ValidationError as e:
        raise _invalid("; ".join(x["msg"] for x in e.errors())) from None
    return save(db, ctx, data, product)


def set_archived(db: Session, ctx: Ctx, id: UUID, archived: bool) -> None:
    access.require(db, ctx, "products.edit")
    get(db, id).archived_at = now() if archived else None
    record(db, ctx, "archive" if archived else "restore", id)


MAGIC = {"image/png": b"\x89PNG\r\n\x1a\n", "image/jpeg": b"\xff\xd8\xff"}


def set_image(db: Session, ctx: Ctx, id: UUID, data_url: str) -> None:
    access.require(db, ctx, "products.edit")
    product = get(db, id)
    header, _, encoded = data_url.partition(",")
    kind = header.removeprefix("data:").removesuffix(";base64")
    try:
        data = base64.b64decode(encoded, validate=True)
    except binascii.Error:
        data = b""
    if kind not in MAGIC or not data.startswith(MAGIC[kind]) or len(data) > 2_000_000:
        raise _invalid("Choose a PNG or JPEG under 2 MB")
    allowed = subscriptions.plan(db, subscriptions.require_current(db, ctx.tenant_id).plan)["limits"]["storage_mb"]
    if subscriptions.usage(db)["storage_mb"] * 1_000_000 - product.image_bytes + len(data) > allowed * 1_000_000:
        raise AppError(409, "plan_limit", f"Your plan allows {allowed} MB of images. Upgrade to add more.")
    storage.put(f"{ctx.tenant_id}/products/{product.id}", data)
    product.image_type, product.image_bytes = kind, len(data)
    record(db, ctx, "set_image", id)


def add_named(db: Session, ctx: Ctx, model, entity: str, values: dict):
    access.require(db, ctx, "products.create")
    if db.scalar(select(model.id).where(func.lower(model.name) == values["name"].lower())):
        raise AppError(409, "name_taken", "That name is already used")
    if values.get("parent_id") and db.get(Category, values["parent_id"]) is None:
        raise not_found()
    if values.get("base_unit_id"):
        base = db.get(Unit, values["base_unit_id"])
        if base is None:
            raise not_found()
        if base.base_unit_id:
            raise _invalid("Convert from a base unit, not from another converted unit")
    row = model(tenant_id=ctx.tenant_id, **values)
    db.add(row)
    db.flush()
    record(db, ctx, "create", row.id, after=values, entity=entity)
    return row
