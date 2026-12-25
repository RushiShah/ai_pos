"""E-invoices and e-way bills for India, and the VAT return for the United Kingdom."""
import re
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.access import service as access
from app.audit import service as audit
from app.auth.deps import CurrentCtx, Db
from app.core.context import Ctx
from app.core.errors import AppError, not_found
from app.finance.models import Expense
from app.government import adapter
from app.government.models import Filing
from app.modules import common
from app.org.models import Branch, LegalEntity
from app.returns.models import Return
from app.sales.models import Invoice, Sale
from app.tenants.models import Tenant

router = APIRouter(prefix="/government", tags=["government"])

GSTIN = re.compile(r"\d{2}[A-Z]{5}\d{4}[A-Z][0-9A-Z]Z[0-9A-Z]")
E_WAY_FROM = Decimal(50000)


class ForSale(BaseModel):
    sale_id: UUID


class Movement(ForSale):
    vehicle: str = Field(min_length=4, max_length=20)
    distance_km: int = Field(ge=1, le=4000)


class Period(BaseModel):
    start: date = Field(alias="from")
    end: date = Field(alias="to")


def _country(db: Session, ctx: Ctx, code: str) -> Tenant:
    tenant = db.get(Tenant, ctx.tenant_id)
    if tenant.country != code:
        raise AppError(409, "not_for_this_country", "This filing does not apply in your country")
    return tenant


def _show(row: Filing) -> dict:
    return {"id": row.id, "kind": row.kind, "subject": row.subject, "reference": row.reference, "status": row.status,
            "created_at": row.created_at, "number": row.request.get("number") or row.subject, **row.response}


def _filed(db: Session, kind: str, subject: str) -> Filing | None:
    return db.scalar(select(Filing).where(Filing.kind == kind, Filing.subject == subject))


def _file(db: Session, ctx: Ctx, kind: str, subject: str, request: dict) -> Filing:
    reference, response = adapter.submit(kind, request)
    row = Filing(tenant_id=ctx.tenant_id, kind=kind, subject=subject, reference=reference, status="accepted",
                 request=request, response=response)
    db.add(row)
    db.flush()
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action=f"government.{kind}",
                 entity_type="government_filing", entity_id=row.id, after={"reference": reference}, ip=ctx.ip)
    return row


def _document(db: Session, ctx: Ctx, sale_id: UUID) -> dict:
    """What the authority needs about one invoiced sale, checked before anything is sent."""
    sale = db.get(Sale, sale_id)
    if sale is None:
        raise not_found()
    access.require(db, ctx, "taxes.edit")
    invoice = db.scalar(select(Invoice).where(Invoice.sale_id == sale_id))
    if invoice is None:
        raise common.invalid("Issue the invoice first")
    entity = db.get(LegalEntity, db.get(Branch, sale.branch_id).legal_entity_id)
    seller = next((v.upper() for r in entity.tax_registrations for v in r.values()
                   if GSTIN.fullmatch(str(v).upper())), None)
    if seller is None:
        raise common.invalid("Add your GSTIN to the legal entity first")
    buyer = (invoice.buyer.get("tax_number") or "").upper()
    if not GSTIN.fullmatch(buyer):
        raise common.invalid("E-invoices are for buyers with a valid GSTIN")
    return {"number": invoice.number, "date": str(sale.sold_at.date()), "seller": seller, "buyer": buyer,
            "lines": [{"name": x["name"], "quantity": x["quantity"], "unit_price": x["unit_price"],
                       "discount": x["discount"]} for x in sale.payload["lines"]],
            "taxes": sale.payload["totals"]["taxes"], "total": sale.payload["totals"]["payable"]}


@router.post("/e-invoice", status_code=201)
def e_invoice(data: ForSale, ctx: CurrentCtx, db: Db):
    _country(db, ctx, "IN")
    request = _document(db, ctx, data.sale_id)
    common.lock(db, f"filing:{data.sale_id}")
    return _show(_filed(db, "e_invoice", str(data.sale_id))
                 or _file(db, ctx, "e_invoice", str(data.sale_id), request))


@router.post("/e-way-bill", status_code=201)
def e_way_bill(data: Movement, ctx: CurrentCtx, db: Db):
    _country(db, ctx, "IN")
    request = _document(db, ctx, data.sale_id)
    if Decimal(request["total"]) <= E_WAY_FROM:
        raise common.invalid(f"An e-way bill is only needed above {E_WAY_FROM}")
    common.lock(db, f"filing:{data.sale_id}")
    if _filed(db, "e_way_bill", str(data.sale_id)):
        raise common.conflict("This invoice already has an e-way bill")
    return _show(_file(db, ctx, "e_way_bill", str(data.sale_id),
                       request | {"vehicle": data.vehicle.upper(), "distance_km": data.distance_km}))


@router.get("/invoices")
def invoices(ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "taxes.view")
    rows = db.scalars(select(Invoice).order_by(Invoice.created_at.desc()).limit(100)).all()
    filed = {(f.kind, f.subject): f.reference for f in db.scalars(select(Filing).where(
        Filing.subject.in_([str(i.sale_id) for i in rows])))}
    return [{"id": i.id, "sale_id": i.sale_id, "number": i.number, "buyer": i.buyer.get("name"),
             "e_invoice": filed.get(("e_invoice", str(i.sale_id))),
             "e_way_bill": filed.get(("e_way_bill", str(i.sale_id)))} for i in rows]


@router.get("/filings")
def filings(ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "taxes.view")
    return [_show(f) for f in db.scalars(select(Filing).order_by(Filing.created_at.desc()).limit(200))]


def _boxes(db: Session, tenant: Tenant, start: date, end: date) -> dict:
    if not 0 <= (end - start).days <= 366:
        raise common.invalid("Choose a period of up to a year")
    zone = ZoneInfo(tenant.timezone)
    low = datetime.combine(start, time.min, zone)
    high = datetime.combine(end + timedelta(days=1), time.min, zone)
    due = sales = Decimal(0)

    def add(sale: Sale, share: Decimal):
        nonlocal due, sales
        totals = sale.payload["totals"]
        due += sum((Decimal(v) for v in totals["taxes"].values()), Decimal(0)) * share
        sales += Decimal(totals["net"]) * share

    for sale in db.scalars(select(Sale).where(Sale.sold_at >= low, Sale.sold_at < high)):
        add(sale, Decimal(1))
    for note in db.scalars(select(Return).where(Return.created_at >= low, Return.created_at < high)):
        sale = db.get(Sale, note.sale_id)
        if sale.total:
            add(sale, -note.total / sale.total)
    expenses = db.scalars(select(Expense).where(Expense.spent_on >= start, Expense.spent_on <= end)).all()
    reclaimed = sum((e.tax_amount for e in expenses), Decimal(0))
    bought = sum((e.amount - e.tax_amount for e in expenses), Decimal(0))
    boxes = {"1": due, "2": Decimal(0), "3": due, "4": reclaimed, "5": due - reclaimed, "6": sales, "7": bought}
    return {key: str(value.quantize(Decimal("0.01"), ROUND_HALF_UP)) for key, value in boxes.items()}


NOTE = ("Input tax comes from recorded expenses. Add tax on stock purchases as expenses, or adjust with your "
        "accountant, before relying on boxes 4 and 7.")


@router.get("/vat-return")
def vat_return(ctx: CurrentCtx, db: Db, start: date = Query(alias="from"), end: date = Query(alias="to")):
    access.require(db, ctx, "taxes.view")
    tenant = _country(db, ctx, "GB")
    return {"boxes": _boxes(db, tenant, start, end), "note": NOTE}


@router.post("/vat-return", status_code=201)
def send_vat_return(data: Period, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "taxes.edit")
    tenant = _country(db, ctx, "GB")
    boxes = _boxes(db, tenant, data.start, data.end)
    common.lock(db, f"filing:vat:{ctx.tenant_id}")
    for f in db.scalars(select(Filing).where(Filing.kind == "vat_return")):
        first, last = (date.fromisoformat(x) for x in f.subject.split(":"))
        if data.start <= last and data.end >= first:
            raise common.conflict(f"A return covering {first} to {last} was already sent")
    return _show(_file(db, ctx, "vat_return", f"{data.start}:{data.end}", {"boxes": boxes}))
