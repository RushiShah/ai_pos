"""Product attachments, one customer's data, and CSV in and out for customers and suppliers."""
import base64
import binascii
import csv
import io
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import delete, or_, select, update

from app.access import service as access
from app.audit import service as audit
from app.auth.deps import CurrentCtx, Db
from app.catalog.csvio import MAX_ROWS, Import, _message, _plain
from app.catalog.models import Product, ProductAttachment
from app.core.errors import AppError, not_found
from app.core.ids import new_id
from app.core.model import now
from app.core.sheets import csv_response
from app.customers import router as customers
from app.customers import service as customer_service
from app.customers.models import Customer, CustomerNote, PointEntry
from app.notify.models import Message
from app.org.router import serialise
from app.orders.models import Order
from app.providers import storage
from app.purchasing import router as purchasing
from app.purchasing.models import Supplier
from app.sales.models import Sale
from app.subscriptions import service as subscriptions

router = APIRouter(tags=["records"])

MAX_FILE = 3_000_000
TYPES = ("application/pdf", "image/png", "image/jpeg", "image/webp", "text/plain", "text/csv")


def _audit(db, ctx, action: str, kind: str, id, **after) -> None:
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action=action, entity_type=kind, entity_id=id,
                 after=after or None, ip=ctx.ip)


# --- product attachments ---

class Upload(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    data_url: str = Field(max_length=4_100_000)


def _product(db, id: UUID) -> Product:
    row = db.get(Product, id)
    if row is None:
        raise not_found()
    return row


def _attachment(db, product_id: UUID, id: UUID) -> ProductAttachment:
    row = db.scalar(select(ProductAttachment).where(ProductAttachment.id == id,
                                                    ProductAttachment.product_id == product_id))
    if row is None:
        raise not_found()
    return row


def _listed(a: ProductAttachment) -> dict:
    return {"id": a.id, "name": a.name, "content_type": a.content_type, "size": a.size, "added_at": a.created_at}


@router.get("/products/{id}/attachments")
def attachments(id: UUID, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "products.view")
    _product(db, id)
    return [_listed(a) for a in db.scalars(select(ProductAttachment).where(ProductAttachment.product_id == id)
                                           .order_by(ProductAttachment.created_at))]


@router.post("/products/{id}/attachments", status_code=201)
def attach(id: UUID, data: Upload, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "products.edit")
    _product(db, id)
    try:
        head, encoded = data.data_url.split(",", 1)
        content = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        raise AppError(422, "validation_error", "That file could not be read") from None
    content_type = head.removeprefix("data:").split(";")[0]
    if content_type not in TYPES:
        raise AppError(422, "validation_error", "Attach a PDF, a picture or a text file")
    if len(content) > MAX_FILE:
        raise AppError(422, "validation_error", "Attach a file of 3 MB or less")
    subscriptions.require_room(db, ctx.tenant_id, "storage_mb")
    row = ProductAttachment(id=new_id(), tenant_id=ctx.tenant_id, product_id=id, name=data.name,
                            content_type=content_type, size=len(content))
    storage.put(f"{ctx.tenant_id}/attachments/{row.id}", content)
    db.add(row)
    db.flush()
    _audit(db, ctx, "product.attach", "product", id, name=data.name)
    return _listed(row)


@router.get("/products/{id}/attachments/{attachment_id}")
def download(id: UUID, attachment_id: UUID, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "products.view")
    row = _attachment(db, id, attachment_id)
    content = storage.get(f"{ctx.tenant_id}/attachments/{row.id}")
    if content is None:
        raise not_found()
    # always saved, never shown in the page, so a file cannot run as part of this site
    return Response(content, media_type=row.content_type, headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(row.name)}"})


@router.delete("/products/{id}/attachments/{attachment_id}", status_code=204)
def remove(id: UUID, attachment_id: UUID, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "products.edit")
    row = _attachment(db, id, attachment_id)
    db.delete(row)
    _audit(db, ctx, "product.detach", "product", id, name=row.name)


# --- one person's data ---

class Erase(BaseModel):
    confirm: str = Field(max_length=200)  # the customer's name, typed


@router.get("/customers/{id}/data")
def customer_data(id: UUID, ctx: CurrentCtx, db: Db):
    customers.require(db, ctx, "export")
    person = customers._get(db, id)
    ids = customer_service.family(db, person.id)
    _audit(db, ctx, "customer.export", "customer", id)
    return {
        "customer": serialise(person),
        "notes": [serialise(n) for n in db.scalars(select(CustomerNote).where(CustomerNote.customer_id.in_(ids)))],
        "sales": [{"number": s.number, "sold_at": s.sold_at, "total": str(s.total), "currency": s.currency}
                  for s in db.scalars(select(Sale).where(Sale.customer_id.in_(ids)).order_by(Sale.sold_at))],
        "points": [{"points": str(p.points), "reason": p.reason, "at": p.created_at}
                   for p in db.scalars(select(PointEntry).where(PointEntry.customer_id.in_(ids)))],
    }


@router.post("/customers/{id}/erase", status_code=204)
def erase(id: UUID, data: Erase, ctx: CurrentCtx, db: Db):
    """Removes who they were. Sales, invoices and the audit log stay, as financial records must."""
    access.require(db, ctx, "tenant.administer")
    person = customers._get(db, id)
    if data.confirm != person.name:
        raise AppError(422, "validation_error", "Type the customer's name exactly to erase their data")
    ids = customer_service.family(db, person.id)
    reached: set[str] = set()
    for row in db.scalars(select(Customer).where(Customer.id.in_(ids))):
        reached |= {v for v in (row.phone, row.email) if v}
        row.name, row.phone, row.email, row.tax_number, row.address = "Erased customer", None, None, None, None
        row.addresses, row.birthday, row.price_group, row.region = [], None, None, ""
        row.marketing_email = row.marketing_sms = False
        row.archived_at = row.archived_at or now()
    db.execute(delete(CustomerNote).where(CustomerNote.customer_id.in_(ids)))
    db.execute(update(Order).where(Order.customer_id.in_(ids)).values(address=""))
    if reached:
        db.execute(update(Message).where(Message.recipient.in_(reached)).values(recipient="erased", body=""))
    _audit(db, ctx, "customer.erase", "customer", id)


# --- CSV ---

COLUMNS = {"customers": ("name", "phone", "email", "tax_number", "address", "price_group"),
           "suppliers": ("name", "contact", "email", "phone", "address", "tax_number")}


def _export(db, kind: str, model):
    rows = db.scalars(select(model).where(model.archived_at.is_(None)).order_by(model.name, model.id))
    columns = COLUMNS[kind]
    return csv_response(f"{kind}.csv", list(columns), ([getattr(r, c) for c in columns] for r in rows))


def _import(db, ctx, kind: str, data: Import, one) -> dict:
    """All rows or none. Row numbers count the header as row 1, as a spreadsheet shows them."""
    reader = csv.DictReader(io.StringIO(data.csv.lstrip("\ufeff")))
    headers = [h.strip().lower() for h in reader.fieldnames or []]
    if "name" not in headers or set(headers) - set(COLUMNS[kind]):
        raise AppError(422, "validation_error", f"Use these columns, including name: {', '.join(COLUMNS[kind])}")
    reader.fieldnames = headers
    rows = list(reader)
    if len(rows) > MAX_ROWS:
        raise AppError(422, "validation_error", f"Import at most {MAX_ROWS} rows at a time")
    counts, errors = {"created": 0, "updated": 0}, []
    everything = db.begin_nested()
    for number, row in enumerate(rows, start=2):
        step = db.begin_nested()
        try:
            if None in row:
                raise ValueError("Too many values in this row")
            counts[one({k: _plain(v) for k, v in row.items() if v and v.strip()})] += 1
            step.commit()
        except (ValueError, ValidationError, AppError) as error:
            step.rollback()
            errors.append({"row": number, "message": _message(error)})
    if errors:
        raise AppError(422, "import_failed", "Nothing was imported. Fix these rows and try again.",
                       {"errors": errors[:100]})
    everything.rollback() if data.dry_run else everything.commit()
    _audit(db, ctx, f"{kind}.import", kind, ctx.tenant_id, **counts)
    return counts


def _upsert(db, ctx, model, schema, existing, values: dict) -> str:
    if existing:
        kept = {k: getattr(existing, k) for k in schema.model_fields if getattr(existing, k, None) is not None}
        for key, value in schema.model_validate(kept | values).model_dump(include=set(values)).items():
            setattr(existing, key, value)
        db.flush()
        return "updated"
    db.add(model(tenant_id=ctx.tenant_id, **schema.model_validate(values).model_dump()))
    db.flush()
    return "created"


def _match(db, model, values: dict, keys: tuple):
    for key in keys:
        if values.get(key):
            found = db.scalar(select(model).where(model.archived_at.is_(None),
                                                  getattr(model, key).ilike(values[key].replace("%", r"\%")
                                                                            .replace("_", r"\_"))).limit(1))
            if found:
                return found
    return None


@router.get("/customers/export")
def export_customers(ctx: CurrentCtx, db: Db):
    customers.require(db, ctx, "export")
    _audit(db, ctx, "customers.export", "customers", ctx.tenant_id)
    return _export(db, "customers", Customer)


@router.post("/customers/import")
def import_customers(data: Import, ctx: CurrentCtx, db: Db):
    customers.require(db, ctx, "create")
    customers.require(db, ctx, "edit")

    def one(values):
        existing = _match(db, Customer, values, ("phone", "email") if values.get("phone") or values.get("email")
                          else ("name",))
        return _upsert(db, ctx, Customer, customers.CustomerIn, existing, values)

    return _import(db, ctx, "customers", data, one)


@router.get("/suppliers/export")
def export_suppliers(ctx: CurrentCtx, db: Db):
    purchasing._anywhere(db, ctx, "suppliers.view")
    return _export(db, "suppliers", Supplier)


@router.post("/suppliers/import")
def import_suppliers(data: Import, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "suppliers.create")
    access.require(db, ctx, "suppliers.edit")
    return _import(db, ctx, "suppliers", data, lambda values: _upsert(
        db, ctx, Supplier, purchasing.SupplierIn, _match(db, Supplier, values, ("name",)), values))
