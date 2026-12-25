"""A private link that lets one wholesale customer, or one supplier, see and do their own part."""
import hashlib
import secrets
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.access import service as access
from app.auth.deps import CurrentCtx, Db, client_ip
from app.catalog import pricing
from app.catalog.models import Product
from app.core import ratelimit
from app.core.context import Ctx
from app.core.db import session_scope
from app.core.errors import AppError, not_found
from app.core.model import now
from app.customers.models import Customer
from app.modules import billing, common
from app.modules import service as modules
from app.org.models import Branch
from app.payments import service as payments
from app.portal.models import PortalLink
from app.purchasing import router as purchasing
from app.purchasing.models import PurchaseOrder, Supplier
from app.tenants.models import Tenant
from app.wholesale import router as wholesale
from app.wholesale.models import Minimum, TradeOrder

router = APIRouter(tags=["portal"])

SUBJECT = {"customer": (Customer, "customers.edit"), "supplier": (Supplier, "suppliers.edit")}


class LinkIn(BaseModel):
    kind: Literal["customer", "supplier"]
    subject_id: UUID
    branch_id: UUID | None = None
    days: int = Field(90, ge=1, le=365)


class OrderIn(BaseModel):
    lines: list[wholesale.OrderLine] = Field(min_length=1, max_length=500)
    note: str = Field("", max_length=500)


class Expected(BaseModel):
    expected_on: date


def _digest(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def _link(link: PortalLink) -> dict:
    return {"id": link.id, "kind": link.kind, "subject_id": link.subject_id, "expires_at": link.expires_at,
            "revoked": link.revoked_at is not None, "last_used_at": link.last_used_at}


@router.post("/portal-links", status_code=201)
def create_link(data: LinkIn, ctx: CurrentCtx, db: Db):
    model, permission = SUBJECT[data.kind]
    access.require(db, ctx, permission)
    if db.get(model, data.subject_id) is None:
        raise not_found()
    if data.kind == "customer":
        if "wholesale" not in modules.active_keys(db):
            raise AppError(403, "module_inactive", "Turn the wholesale module on first")
        if data.branch_id is None or db.get(Branch, data.branch_id) is None:
            raise common.invalid("Choose the branch their orders go to")
    secret = secrets.token_urlsafe(32)
    row = PortalLink(tenant_id=ctx.tenant_id, kind=data.kind, subject_id=data.subject_id, branch_id=data.branch_id,
                     token_hash=_digest(secret), created_by=ctx.user_id, expires_at=now() + timedelta(days=data.days))
    db.add(row)
    db.flush()
    common.record(db, ctx, "portal_link.create", "portal_link", row.id, kind=data.kind)
    return {**_link(row), "token": f"{ctx.tenant_id}.{secret}"}  # never shown again


@router.get("/portal-links")
def links(subject_id: UUID, kind: Literal["customer", "supplier"], ctx: CurrentCtx, db: Db):
    access.require(db, ctx, SUBJECT[kind][1])
    return [_link(x) for x in db.scalars(select(PortalLink).where(
        PortalLink.subject_id == subject_id, PortalLink.kind == kind).order_by(PortalLink.created_at.desc()))]


@router.post("/portal-links/{id}/revoke")
def revoke(id: UUID, ctx: CurrentCtx, db: Db):
    row = db.get(PortalLink, id)
    if row is None:
        raise not_found()
    access.require(db, ctx, SUBJECT[row.kind][1])
    row.revoked_at = row.revoked_at or now()
    db.flush()
    common.record(db, ctx, "portal_link.revoke", "portal_link", id)
    return _link(row)


# --- the holder's side ---

@dataclass(frozen=True)
class Guest:
    tenant_id: UUID
    kind: str
    subject_id: UUID
    branch_id: UUID | None
    ctx: Ctx  # acts in the name of whoever made the link


def guest(request: Request) -> Guest:
    ratelimit.hit(f"portal:{client_ip(request)}", 300, 60)
    bad = AppError(401, "link_invalid", "This link no longer works. Ask for a new one.")
    tenant, _, secret = request.headers.get("x-portal-token", "").partition(".")
    try:
        tenant_id = UUID(tenant)
    except ValueError:
        raise bad from None
    with session_scope(tenant_id) as db:
        link = db.scalar(select(PortalLink).where(PortalLink.token_hash == _digest(secret)))
        if (link is None or link.revoked_at or link.expires_at < now()
                or db.get(Tenant, tenant_id).status != "active"):
            raise bad
        link.last_used_at = now()
        return Guest(tenant_id, link.kind, link.subject_id, link.branch_id,
                     Ctx(tenant_id=tenant_id, user_id=link.created_by, session_id=link.id, ip=client_ip(request)))


def guest_db(who: Guest = Depends(guest)):
    with session_scope(who.tenant_id) as db:
        yield db


def _only(who: Guest, kind: str) -> None:
    if who.kind != kind:
        raise AppError(403, "forbidden", "This link is not for that")


Holder = Depends(guest)
Books = Depends(guest_db, scope="function")


@router.get("/portal/me")
def me(who: Guest = Holder, db: Session = Books):
    tenant = db.get(Tenant, who.tenant_id)
    subject = db.get(SUBJECT[who.kind][0], who.subject_id)
    return {"kind": who.kind, "business": tenant.name, "name": subject.name, "currency": tenant.currency}


def _buyer(who: Guest, db: Session) -> Customer:
    _only(who, "customer")
    if "wholesale" not in modules.active_keys(db):
        raise AppError(403, "module_inactive", "Ordering is not switched on")
    return db.get(Customer, who.subject_id)


@router.get("/portal/products")
def products(who: Guest = Holder, db: Session = Books):
    """Names and this customer's prices. No costs, no stock figures."""
    buyer = _buyer(who, db)
    money = lambda value: payments.money(db, who.tenant_id, value)  # noqa: E731
    out = []
    for p in db.scalars(select(Product).where(Product.archived_at.is_(None)).order_by(Product.name).limit(1000)):
        least = db.scalar(select(func.max(Minimum.min_quantity)).where(
            Minimum.product_id == p.id,
            or_(Minimum.customer_group.is_(None), Minimum.customer_group == buyer.price_group)))
        out.append({"product_id": p.id, "name": p.name, "sku": p.sku,
                    "minimum": billing.plain(least) if least else None,
                    "price": money(pricing.price_for(db, p, branch_id=who.branch_id,
                                                     customer_group=buyer.price_group))})
    return out


def _order(db: Session, order: TradeOrder) -> dict:
    total = sum((Decimal(x["quantity"]) * Decimal(x["unit_price"]) for x in order.lines), Decimal(0))
    return {"number": order.number, "status": order.status, "created_at": order.created_at,
            "total": payments.money(db, order.tenant_id, total),
            "lines": [{k: x[k] for k in ("name", "quantity", "delivered", "unit_price")} for x in order.lines]}


@router.post("/portal/orders", status_code=201)
def place_order(data: OrderIn, who: Guest = Holder, db: Session = Books):
    buyer = _buyer(who, db)
    order = wholesale.place(db, who.ctx, wholesale.OrderIn(
        branch_id=who.branch_id, customer_id=buyer.id, lines=data.lines, note=data.note))
    return _order(db, order)


@router.get("/portal/orders")
def orders(who: Guest = Holder, db: Session = Books):
    buyer = _buyer(who, db)
    return [_order(db, o) for o in db.scalars(select(TradeOrder).where(TradeOrder.customer_id == buyer.id)
                                              .order_by(TradeOrder.created_at.desc()).limit(100))]


@router.get("/portal/statement")
def statement(who: Guest = Holder, db: Session = Books):
    return wholesale.statement_for(db, who.ctx, _buyer(who, db))


@router.get("/portal/purchase-orders")
def purchase_orders(who: Guest = Holder, db: Session = Books):
    _only(who, "supplier")
    rows = db.scalars(select(PurchaseOrder).where(
        PurchaseOrder.supplier_id == who.subject_id, PurchaseOrder.status.in_((*purchasing.OPEN, "received")))
        .order_by(PurchaseOrder.number.desc()).limit(200))
    return [{"id": o.id, "number": o.number, "status": o.status, "expected_on": o.expected_on,
             "lines": [{k: x[k] for k in ("name", "quantity", "received", "unit_cost")} for x in o.lines]}
            for o in rows]


@router.post("/portal/purchase-orders/{id}/expected")
def promise(id: UUID, data: Expected, who: Guest = Holder, db: Session = Books):
    _only(who, "supplier")
    order = db.get(PurchaseOrder, id, with_for_update=True)
    if order is None or order.supplier_id != who.subject_id or order.status not in purchasing.OPEN:
        raise not_found()
    order.expected_on = data.expected_on
    db.flush()
    common.record(db, who.ctx, "purchase.promised", "purchasing", id, expected_on=str(data.expected_on),
                  by="supplier")
    return {"ok": True}
