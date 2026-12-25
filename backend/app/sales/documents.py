"""Quotes, sales orders, invoices and cancelled baskets."""
import re
from datetime import timedelta
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.tenants.models import Tenant
from app.localization.formats import address_lines
from app.access import service as access
from app.audit import service as audit
from app.auth.deps import CurrentCtx, Db
from app.auth.schemas import Name
from app.catalog import pricing
from app.catalog.models import Product
from app.core.context import Ctx
from app.core.db import session_scope
from app.core.errors import AppError, not_found
from app.core.ids import new_id
from app.core.types import Money, Quantity
from app.customers.models import Customer
from app.org.models import Branch, LegalEntity, Register
from app.payments import service as payments
from app.payments.router import TillReceived, check_method, till_guard
from app.pos import devices
from app.sales import ingest
from app.payments.models import Payment
from app.sales.models import Cancellation, Invoice, Sale, SalesDocument
from app.sales.router import _get, receipt_text
from app.settings_ import registry, service as settings
from app.users.models import User

router = APIRouter(tags=["sales documents"])



def _prefix(db, ctx, value: str) -> None:
    if not re.fullmatch(r"[A-Za-z0-9/-]{0,10}", value):
        raise AppError(422, "validation_error", "Use up to 10 letters, digits, - or /")


for _key, _default in (("receipt", ""), ("quote", "Q"), ("order", "SO"), ("invoice", "INV"), ("credit_note", "CN")):
    registry.define(f"numbering.{_key}_prefix", str, _default, ["tenant"], check=_prefix)
registry.define("tax.region", str, "", ["tenant", "branch"], check=_prefix)  # the business's own state

registry.define("pos.sale_fields", list[Name], [], ["tenant"],
                check=lambda db, ctx, value: _at_most(value, 10))
registry.define("sales.orders_enabled", bool, False, ["tenant"])
registry.define("sales.invoices_enabled", bool, False, ["tenant"])
registry.define("sales.quote_valid_days", Annotated[int, Field(ge=1, le=365)], 30, ["tenant"])


def _at_most(value: list, limit: int) -> None:
    if len(value) > limit:
        raise AppError(422, "validation_error", f"At most {limit} sale fields")


def _off(what: str) -> AppError:
    return AppError(403, "feature_off", f"{what} are not switched on for your business")


def _branches(db: Session, ctx, permission: str) -> set[UUID] | None:
    allowed = access.allowed_ids(db, ctx, permission, "branch")
    if allowed == set():
        raise AppError(403, "forbidden", "You do not have permission to do this")
    return allowed


def _next(db: Session, key: str, column, *where) -> int:
    """The next number in a series. The lock holds until commit, so numbers never repeat or skip."""
    db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(key, 0))))
    return db.scalar(select(func.coalesce(func.max(column), 0)).where(*where)) + 1


# --- cancelled baskets ---

class CancelledLine(BaseModel):
    name: Name
    quantity: Quantity


class CancellationIn(BaseModel):
    id: UUID
    cashier_id: UUID
    cancelled_at: AwareDatetime
    reason: Name
    total: Money
    lines: list[CancelledLine] = Field(min_length=1, max_length=500)


@router.post("/pos/cancellations")
def cancelled(data: CancellationIn, till: devices.Till = Depends(devices.identify)):
    with session_scope(till.tenant_id) as db:
        db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(str(data.id), 0))))
        if db.scalar(select(Cancellation.id).where(Cancellation.id == data.id)):
            return {"ok": True}
        if db.get(User, data.cashier_id) is None:
            raise not_found()
        db.add(Cancellation(tenant_id=till.tenant_id, device_id=till.device_id,
                            branch_id=db.get(Register, till.register_id).branch_id,
                            **data.model_dump(exclude={"lines"}),
                            lines=[line.model_dump(mode="json") for line in data.lines]))
    return {"ok": True}


@router.get("/cancellations")
def cancellations(ctx: CurrentCtx, db: Db):
    allowed = _branches(db, ctx, "sales.view")
    query = select(Cancellation)
    if allowed is not None:
        query = query.where(Cancellation.branch_id.in_(allowed))
    return [{"id": c.id, "cancelled_at": c.cancelled_at, "reason": c.reason, "total": f"{c.total:.2f}",
             "cashier": db.get(User, c.cashier_id).name, "lines": c.lines}
            for c in db.scalars(query.order_by(Cancellation.cancelled_at.desc()).limit(500))]


# --- quotes and sales orders ---

class DocumentLine(BaseModel):
    product_id: UUID
    name: Name
    quantity: Quantity
    unit_price: Money
    choices: list[UUID] = []


class DocumentIn(BaseModel):
    id: UUID | None = None
    kind: Literal["quote", "order"]
    cashier_id: UUID
    approved_by: UUID | None = None
    customer: ingest.CustomerRef | None = None
    lines: list[DocumentLine] = Field(min_length=1, max_length=500)
    total: Money
    note: str = Field("", max_length=500)


def _document(db: Session, d: SalesDocument) -> dict:
    customer = d.customer_id and db.get(Customer, d.customer_id)
    days = settings.get(db, "sales.quote_valid_days")
    return {"id": d.id, "kind": d.kind, "number": d.number, "status": d.status, "created_at": d.created_at,
            "valid_until": d.created_at + timedelta(days=days), "total": str(d.total), "note": d.note,
            "deposit": payments.money(db, d.tenant_id, payments.paid(db, document_id=d.id)),
            "lines": d.lines, "customer": customer and {"id": customer.id, "name": customer.name,
                                                        "phone": customer.phone}}


@router.post("/pos/documents", status_code=201)
def create_document(data: DocumentIn, till: devices.Till = Depends(devices.identify)):
    with session_scope(till.tenant_id) as db:
        if till.revoked:
            raise AppError(401, "device_revoked", "This till has been switched off by an administrator")
        if data.kind == "order" and not settings.get(db, "sales.orders_enabled"):
            raise _off("Sales orders")
        scope = access.Scope("register", till.register_id)
        if not ingest.may(db, till.tenant_id, data.cashier_id, "sales.create", scope):
            raise AppError(403, "forbidden", "This cashier may not sell on this till")
        if data.id and (existing := db.scalar(select(SalesDocument).where(SalesDocument.id == data.id))):
            return _document(db, existing)

        branch_id = db.get(Register, till.register_id).branch_id
        customer = ingest.find_customer(db, till.tenant_id, data.customer)
        approved = any(ingest.may(db, till.tenant_id, who, "sales.approve", scope)
                       for who in (data.cashier_id, data.approved_by))
        for line in data.lines:
            product = db.get(Product, line.product_id)
            if product is None:
                raise not_found()
            listed = pricing.price_for(db, product, branch_id=branch_id, quantity=line.quantity,
                                       customer_group=customer.price_group if customer else None)
            if line.unit_price != listed and not approved:
                raise AppError(403, "approval_needed", f"{line.name}: a different price needs approval")

        sequence = _next(db, f"{till.tenant_id}:{data.kind}", SalesDocument.sequence, SalesDocument.kind == data.kind)
        row = SalesDocument(id=data.id or new_id(), tenant_id=till.tenant_id, kind=data.kind, sequence=sequence,
                            number=f"{settings.get(db, f'numbering.{data.kind}_prefix') or data.kind}-{sequence:06d}", branch_id=branch_id,
                            cashier_id=data.cashier_id, customer_id=customer and customer.id,
                            lines=[line.model_dump(mode="json") for line in data.lines], total=data.total,
                            note=data.note)
        db.add(row)
        db.flush()
        audit.record(db, tenant_id=till.tenant_id, actor_id=data.cashier_id, action="document.create",
                     entity_type="sales_document", entity_id=row.id, after={"number": row.number})
        return _document(db, row)


@router.get("/pos/documents")
def open_documents(till: devices.Till = Depends(devices.identify)):
    with session_scope(till.tenant_id) as db:
        if till.revoked:
            raise AppError(401, "device_revoked", "This till has been switched off by an administrator")
        branch_id = db.get(Register, till.register_id).branch_id
        rows = db.scalars(select(SalesDocument).where(SalesDocument.branch_id == branch_id,
                                                      SalesDocument.status == "open")
                          .order_by(SalesDocument.created_at.desc()).limit(200))
        return [_document(db, d) for d in rows]


@router.get("/documents")
def documents(ctx: CurrentCtx, db: Db):
    allowed = _branches(db, ctx, "sales.view")
    query = select(SalesDocument)
    if allowed is not None:
        query = query.where(SalesDocument.branch_id.in_(allowed))
    return [_document(db, d) for d in db.scalars(query.order_by(SalesDocument.created_at.desc()).limit(500))]


@router.post("/documents/{id}/cancel")
def cancel_document(id: UUID, ctx: CurrentCtx, db: Db):
    row = db.get(SalesDocument, id, with_for_update=True)
    if row is None:
        raise not_found()
    access.require(db, ctx, "sales.edit", access.Scope("branch", row.branch_id))
    if row.status != "open":
        raise AppError(409, "not_open", "Only an open quote or order can be cancelled")
    if payments.paid(db, document_id=id):
        raise AppError(409, "has_deposit", "A deposit was taken. It can be cancelled once refunds are available.")
    row.status = "cancelled"
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action="document.cancel",
                 entity_type="sales_document", entity_id=id, ip=ctx.ip)
    return {"ok": True}


@router.post("/pos/documents/{id}/deposit")
def deposit(id: UUID, data: TillReceived, till: devices.Till = Depends(devices.identify)):
    with session_scope(till.tenant_id) as db:
        register = till_guard(db, till, data.cashier_id)
        row = db.get(SalesDocument, id, with_for_update=True)
        if row is None or row.branch_id != register.branch_id:
            raise not_found()
        if not db.scalar(select(Payment.id).where(Payment.id == data.id)):
            check_method(db, register.branch_id, data.method)
            if row.kind != "order" or row.status != "open":
                raise AppError(409, "not_open", "A deposit is taken on an open sales order")
            if payments.paid(db, document_id=id) + data.amount > row.total:
                raise AppError(422, "validation_error", "That is more than the order")
            payments.receive(db, till.tenant_id, id=data.id, method=data.method, amount=data.amount,
                             reference=data.reference, branch_id=register.branch_id, register_id=register.id,
                             received_by=data.cashier_id, document_id=id)
        return _document(db, row)


# --- invoices ---

class Buyer(BaseModel):
    name: Name
    address: str = Field("", max_length=500)
    tax_number: str = Field("", max_length=100)


@router.post("/sales/{id}/invoice")
def invoice(id: UUID, buyer: Buyer, ctx: CurrentCtx, db: Db):
    sale: Sale = _get(db, ctx, id, "sales.create")
    if not settings.get(db, "sales.invoices_enabled"):
        raise _off("Invoices")
    entity = db.get(LegalEntity, db.get(Branch, sale.branch_id).legal_entity_id)
    sequence = _next(db, f"{entity.id}:invoice", Invoice.sequence, Invoice.legal_entity_id == entity.id)
    # checked after the lock, so two requests for one sale cannot both issue
    existing = db.scalar(select(Invoice).where(Invoice.sale_id == id))
    if existing:
        return {"number": existing.number, "text": existing.text}
    number = f"{settings.get(db, 'numbering.invoice_prefix') or 'INV'}-{sequence:06d}"
    label = settings.get(db, "tax.number_label")
    seller = [entity.name, *(" ".join(r.values()) for r in entity.tax_registrations),
              *address_lines(db.get(Tenant, ctx.tenant_id).country, db.get(Branch, sale.branch_id).address)]
    to = [buyer.name, buyer.address, buyer.tax_number and f"{label}: {buyer.tax_number}"]
    customer = sale.customer_id and db.get(Customer, sale.customer_id)
    if customer and customer.reverse_charge:
        to.append("Reverse charge: the buyer accounts for the tax.")
    text = "\n".join(filter(None, [f"{settings.get(db, 'invoice.title')} {number}", "From:", *seller, "To:", *to, "",
                                   receipt_text(db, sale), settings.get(db, "invoice.footer")]))
    db.add(Invoice(tenant_id=ctx.tenant_id, legal_entity_id=entity.id, sequence=sequence, number=number,
                   sale_id=id, buyer=buyer.model_dump(), text=text))
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action="sale.invoice", entity_type="sale",
                 entity_id=id, after={"number": number}, ip=ctx.ip)
    return {"number": number, "text": text}
