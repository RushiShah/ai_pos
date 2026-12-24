import csv
import io
from uuid import UUID

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, select

from app.access import service as access
from app.auth.deps import CurrentCtx, Db
from app.catalog import schemas, service
from app.catalog.models import Brand, Category, Product
from app.core.errors import AppError
from app.tax.models import TaxCategory

router = APIRouter(tags=["catalog import and export"])

COLUMNS = ("sku", "name", "type", "category", "brand", "price", "cost", "tax_category", "barcodes", "tags")
MAX_ROWS = 5000
# spreadsheets run a cell that starts with one of these as a formula
RISKY = ("=", "+", "-", "@", "\t", "\r")


class Import(BaseModel):
    csv: str = Field(max_length=2_000_000)
    dry_run: bool = False


def _safe(value) -> str:
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(RISKY) else text


def _plain(value: str) -> str:
    value = value.strip()
    return value[1:] if value.startswith("'") and value[1:].startswith(RISKY) else value


@router.get("/products/export")
def export(ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "products.export")
    with_cost = service.sees_cost(db, ctx)
    columns = [c for c in COLUMNS if c != "cost" or with_cost]
    names = {model: dict(db.execute(select(model.id, model.name)).all())
             for model in (Category, Brand, TaxCategory)}
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(columns)
    products = db.scalars(select(Product).where(Product.archived_at.is_(None)).order_by(Product.name, Product.id)).all()
    described = service.describe(db, products, with_cost)
    for p, d in zip(products, described):
        row = {**d, "category": names[Category].get(p.category_id), "brand": names[Brand].get(p.brand_id),
               "tax_category": names[TaxCategory].get(p.tax_category_id),
               "barcodes": ";".join(d["barcodes"]), "tags": ";".join(d["tags"])}
        writer.writerow([_safe(row.get(c)) for c in columns])
    service.record(db, ctx, "export", None, after={"count": len(products)})
    return Response(out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="products.csv"'})


def _named_id(db, ctx, model, name: str, cache: dict):
    key = (model, name.lower())
    if key not in cache:
        row = db.scalar(select(model).where(func.lower(model.name) == name.lower()))
        if row is None:
            if model is TaxCategory:
                raise ValueError(f"Unknown tax category {name}")
            row = model(tenant_id=ctx.tenant_id, name=name)
            db.add(row)
            db.flush()
        cache[key] = row.id
    return cache[key]


def _apply(db, ctx, row: dict, cache: dict) -> str:
    values = {k: _plain(v) for k, v in row.items() if v and v.strip()}
    for column, model in (("category", Category), ("brand", Brand), ("tax_category", TaxCategory)):
        if column in values:
            values[f"{column}_id"] = _named_id(db, ctx, model, values.pop(column), cache)
    for column in ("barcodes", "tags"):
        if column in values:
            values[column] = [v.strip() for v in values[column].split(";") if v.strip()]
    existing = values.get("sku") and db.scalar(
        select(Product).where(func.lower(Product.sku) == values["sku"].lower()))
    if existing:
        current = service.describe(db, [existing], True)[0]
        merged = {k: current[k] for k in (*service.PLAIN, "barcodes", "components")} | values
        merged |= {"type": current["type"], "sku": current["sku"]}
        service.save(db, ctx, schemas.ProductIn.model_validate(merged), existing)
        return "updated"
    service.save(db, ctx, schemas.ProductIn.model_validate(values))
    return "created"


def _message(error: Exception) -> str:
    if isinstance(error, ValidationError):
        return "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors())
    return getattr(error, "message", str(error))


@router.post("/products/import")
def import_products(data: Import, ctx: CurrentCtx, db: Db):
    """All rows or none. Row numbers count the header as row 1, as a spreadsheet shows them."""
    access.require(db, ctx, "products.create")
    access.require(db, ctx, "products.edit")
    reader = csv.DictReader(io.StringIO(data.csv.lstrip("\ufeff")))
    headers = [h.strip().lower() for h in reader.fieldnames or []]
    if "name" not in headers or set(headers) - set(COLUMNS):
        raise AppError(422, "validation_error", f"Use these columns, including name: {', '.join(COLUMNS)}")
    if "cost" in headers and not service.sees_cost(db, ctx):
        raise service.forbidden()
    reader.fieldnames = headers
    rows = list(reader)
    if len(rows) > MAX_ROWS:
        raise AppError(422, "validation_error", f"Import at most {MAX_ROWS} rows at a time")

    counts, errors, cache = {"created": 0, "updated": 0}, [], {}
    everything = db.begin_nested()
    for number, row in enumerate(rows, start=2):
        one, known = db.begin_nested(), dict(cache)
        try:
            if None in row:
                raise ValueError("Too many values in this row")
            counts[_apply(db, ctx, row, cache)] += 1
            one.commit()
        except (ValueError, AppError) as error:
            one.rollback()
            cache = known  # names created by the failed row are gone again
            errors.append({"row": number, "message": _message(error)})
    if errors:
        raise AppError(422, "import_failed", "Nothing was imported. Fix these rows and try again.",
                       {"errors": errors[:100]})
    if data.dry_run:
        everything.rollback()
    else:
        everything.commit()
    return counts
