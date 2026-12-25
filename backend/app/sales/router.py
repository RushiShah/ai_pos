from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import exists, func, select

from app.access import service as access
from app.audit import service as audit
from app.auth.deps import CurrentCtx, Db
from app.auth.schemas import Name
from app.core.db import session_scope
from app.core.errors import AppError, not_found
from app.pos import devices
from app.providers import registry
from app.sales import ingest
from app.sales.models import Invoice, Sale, SaleNote
from app.sales.schemas import SaleIn
from app.settings_ import service as settings
from app.tenants.models import Tenant
from app.users.models import User

router = APIRouter(tags=["sales"])


class Resolve(BaseModel):
    note: Name


class Send(BaseModel):
    channel: Literal["email", "sms", "whatsapp"]
    to: str = Field(min_length=3, max_length=200)


@router.post("/pos/sales")
def submit(data: SaleIn, till: devices.Till = Depends(devices.identify)):
    with session_scope(till.tenant_id) as db:
        sale, conflict = ingest.ingest(db, till, data)
        result = {"id": sale.id, "flags": sale.flags} if sale else None
    if conflict:  # raised after the commit, so the conflicting copy is kept
        raise AppError(409, "sale_conflict", conflict)
    return result


def _summary(db, s: Sale) -> dict:
    return {"cashier": db.get(User, s.cashier_id).name,
            "id": s.id, "number": s.number, "sold_at": s.sold_at, "total": str(s.total), "currency": s.currency,
            "branch_id": s.branch_id, "customer_id": s.customer_id, "customer": (s.payload["customer"] or {}).get("name") or None, "cashier_id": s.cashier_id, "flags": s.flags}


def _get(db, ctx, id: UUID, permission: str = "sales.view") -> Sale:
    sale = db.get(Sale, id)
    if sale is None or not access.can(db, ctx, "sales.view", access.Scope("branch", sale.branch_id)):
        raise not_found()
    access.require(db, ctx, permission, access.Scope("branch", sale.branch_id))
    return sale


@router.get("/sales")
def sales(ctx: CurrentCtx, db: Db, flagged: bool = False):
    allowed = access.allowed_ids(db, ctx, "sales.view", "branch")
    query = select(Sale)
    if allowed is not None:
        if not allowed:
            raise AppError(403, "forbidden", "You do not have permission to do this")
        query = query.where(Sale.branch_id.in_(allowed))
    if flagged:
        conflicted = exists().where(SaleNote.sale_id == Sale.id, SaleNote.kind == "conflict")
        resolved = exists().where(SaleNote.sale_id == Sale.id, SaleNote.kind == "resolved")
        query = query.where((func.cardinality(Sale.flags) > 0) | conflicted, ~resolved)
    return [_summary(db, s) for s in db.scalars(query.order_by(Sale.sold_at.desc()).limit(500))]


@router.get("/sales/{id}")
def one(id: UUID, ctx: CurrentCtx, db: Db):
    sale = _get(db, ctx, id)
    notes = db.scalars(select(SaleNote).where(SaleNote.sale_id == id)).all()
    data = sale.payload
    invoice = db.scalar(select(Invoice).where(Invoice.sale_id == id))
    return {**_summary(db, sale), "lines": data["lines"], "totals": data["totals"], "tendered": data["tendered"],
            "buyer": data["customer"], "note": data["note"], "fields": data.get("fields", {}),
            "invoice": invoice and invoice.number, "invoice_text": invoice and invoice.text,
            "can_invoice": settings.get(db, "sales.invoices_enabled"),
            "conflicts": sum(n.kind == "conflict" for n in notes),
            "resolutions": [n.detail["note"] for n in notes if n.kind == "resolved"]}


@router.post("/sales/{id}/resolve")
def resolve(id: UUID, data: Resolve, ctx: CurrentCtx, db: Db):
    _get(db, ctx, id, "sales.approve")
    db.add(SaleNote(tenant_id=ctx.tenant_id, sale_id=id, kind="resolved", actor_id=ctx.user_id,
                    detail={"note": data.note}))
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action="sale.resolve", entity_type="sale",
                 entity_id=id, after={"note": data.note}, ip=ctx.ip)
    return {"ok": True}


def receipt_text(db, sale: Sale) -> str:
    data, tenant = sale.payload, db.get(Tenant, sale.tenant_id)
    lines = [f"{line['quantity']} x {line['name']} @ {line['unit_price']}" for line in data["lines"]]
    taxes = [f"{name}: {value}" for name, value in data["totals"]["taxes"].items()]
    return "\n".join(filter(None, [
        tenant.branding.get("receipt_header") or tenant.name, f"Receipt {sale.number}", *(f"{k}: {v}" for k, v in data.get("fields", {}).items()), *lines, *taxes,
        f"Total {sale.currency} {data['totals']['payable']}", tenant.branding.get("receipt_footer")]))


def _send(db, sale: Sale, data: Send, actor_id) -> dict:
    text = receipt_text(db, sale)
    if data.channel == "email":
        result = registry.email().send(data.to, f"Receipt {sale.number}", text)
    else:  # WhatsApp is simulated by the same message store as SMS
        result = registry.sms().send(data.to, text)
    audit.record(db, tenant_id=sale.tenant_id, actor_id=actor_id, action="sale.send_receipt", entity_type="sale",
                 entity_id=sale.id, after={"channel": data.channel})
    return {"simulated": result.simulated}


@router.post("/pos/sales/{id}/receipt")
def till_receipt(id: UUID, data: Send, till: devices.Till = Depends(devices.identify)):
    with session_scope(till.tenant_id) as db:
        sale = db.get(Sale, id)
        if till.revoked or sale is None or sale.device_id != till.device_id:
            raise not_found()
        return _send(db, sale, data, sale.cashier_id)


@router.post("/sales/{id}/receipt")
def receipt(id: UUID, data: Send, ctx: CurrentCtx, db: Db):
    return _send(db, _get(db, ctx, id), data, ctx.user_id)


@router.post("/sales/{id}/reprint")
def reprint(id: UUID, ctx: CurrentCtx, db: Db):
    sale = _get(db, ctx, id)
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action="sale.reprint", entity_type="sale",
                 entity_id=id, ip=ctx.ip)
    return {"text": receipt_text(db, sale)}
