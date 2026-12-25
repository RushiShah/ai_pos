"""Keys and webhooks for other systems, and the public API they use."""
import hashlib
import secrets
from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.platform import flags
from app.access import service as access
from app.auth.deps import CurrentCtx, Db
from app.auth.schemas import Name
from app.catalog import pricing
from app.catalog.models import Product
from app.core import breaker, ratelimit
from app.core.db import session_scope
from app.core.errors import AppError, not_found
from app.core.ids import new_id
from app.core.model import now
from app.integrations import webhooks
from app.integrations.models import ApiKey, ApiUsage, Delivery, Idempotent, Webhook
from app.modules import billing, common
from app.notify import service as notify
from app.notify.models import Message
from app.orders import service as orders
from app.orders.models import Channel, Order
from app.org.models import Branch
from app.payments import service as payments
from app.settings_ import registry as settings_registry, service as settings
from app.tenants.models import Tenant

SCOPES = ("catalog:read", "orders:read", "orders:write")

settings_registry.define("api.requests_per_minute", int, 120, ["tenant"])

router = APIRouter(tags=["integrations"])


def _invalid(message: str) -> AppError:
    return AppError(422, "validation_error", message)


def _digest(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


class KeyIn(BaseModel):
    name: Name
    scopes: list[str] = Field(min_length=1, max_length=10)
    sandbox: bool = False


class HookIn(BaseModel):
    url: str = Field(min_length=8, max_length=500)
    events: list[str] = Field(min_length=1, max_length=10)


def _key(k: ApiKey) -> dict:
    return {"id": k.id, "name": k.name, "prefix": k.prefix, "scopes": k.scopes, "sandbox": k.sandbox,
            "created_at": k.created_at, "last_used_at": k.last_used_at, "calls": k.calls,
            "revoked": k.revoked_at is not None}


@router.get("/api-keys")
def keys(ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "security.administer")
    return [_key(k) for k in db.scalars(select(ApiKey).order_by(ApiKey.created_at.desc()))]


@router.post("/api-keys", status_code=201)
def add_key(data: KeyIn, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "security.administer")
    if not set(data.scopes) <= set(SCOPES):
        raise _invalid("Scopes are " + ", ".join(SCOPES))
    secret = secrets.token_urlsafe(32)
    # the business id in the key says whose records to look in; the secret proves the caller
    prefix = f"pk_{'test' if data.sandbox else 'live'}_{ctx.tenant_id.hex}"
    row = ApiKey(tenant_id=ctx.tenant_id, name=data.name, prefix=prefix[:20], secret_hash=_digest(secret),
                 scopes=data.scopes, sandbox=data.sandbox, created_by=ctx.user_id, calls=0)
    db.add(row)
    db.flush()
    common.record(db, ctx, "api_key.create", "api_key", row.id, name=row.name, scopes=row.scopes)
    return {**_key(row), "key": f"{prefix}_{secret}"}  # never shown again


@router.post("/api-keys/{id}/revoke")
def revoke(id: UUID, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "security.administer")
    row = db.get(ApiKey, id)
    if row is None:
        raise not_found()
    row.revoked_at = row.revoked_at or now()
    common.record(db, ctx, "api_key.revoke", "api_key", id)
    return _key(row)


@router.get("/api-keys/{id}/usage")
def usage(id: UUID, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "security.administer")
    return [{"day": u.day, "calls": u.calls} for u in db.scalars(
        select(ApiUsage).where(ApiUsage.key_id == id).order_by(ApiUsage.day.desc()).limit(90))]


# --- what could not be delivered ---

@router.get("/dead-letters")
def dead_letters(ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "security.administer")
    urls = {h.id: h.url for h in db.scalars(select(Webhook))}
    hooks = [{"kind": "webhook", "id": d.id, "to": urls.get(d.webhook_id, "(removed)"), "what": d.event,
              "error": d.error, "attempts": d.attempts, "at": d.created_at}
             for d in db.scalars(select(Delivery).where(Delivery.status == "failed")
                                 .order_by(Delivery.created_at.desc()).limit(200))]
    messages = [{"kind": "message", "id": m.id, "to": m.recipient, "what": m.subject, "error": m.error,
                 "attempts": m.attempts, "at": m.created_at}
                for m in db.scalars(select(Message).where(Message.status == "failed")
                                    .order_by(Message.created_at.desc()).limit(200))]
    return hooks + messages


@router.post("/dead-letters/{kind}/{id}/retry")
def retry_dead(kind: Literal["webhook", "message"], id: UUID, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "security.administer")
    row = db.get(Delivery if kind == "webhook" else Message, id, with_for_update=True)
    if row is None or row.status != "failed":
        raise not_found()
    row.attempts = 0
    if kind == "webhook":
        breaker.reset(f"webhook:{row.webhook_id}")
        row.status, row.next_at = "pending", now()
    else:
        breaker.reset(f"provider:{row.channel}")
        notify.attempt(row)
    common.record(db, ctx, "dead_letter.retry", kind, id)
    return {"ok": True}


def _hook(h: Webhook) -> dict:
    return {"id": h.id, "url": h.url, "events": h.events, "active": h.active}


@router.get("/webhooks")
def hooks(ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "security.administer")
    return [_hook(h) for h in db.scalars(select(Webhook).order_by(Webhook.created_at))]


@router.post("/webhooks", status_code=201)
def add_hook(data: HookIn, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "security.administer")
    if not set(data.events) <= set(webhooks.EVENTS):
        raise _invalid("Events are " + ", ".join(webhooks.EVENTS))
    try:
        webhooks.check_address(data.url)
    except ValueError as error:
        raise _invalid(str(error)) from None
    row = Webhook(tenant_id=ctx.tenant_id, url=data.url, events=data.events, secret=secrets.token_hex(32),
                  active=True)
    db.add(row)
    db.flush()
    common.record(db, ctx, "webhook.create", "webhook", row.id, url=row.url)
    return {**_hook(row), "secret": row.secret}  # shown once, for checking signatures


@router.delete("/webhooks/{id}", status_code=204)
def drop_hook(id: UUID, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "security.administer")
    row = db.get(Webhook, id)
    if row is None:
        raise not_found()
    db.delete(row)
    common.record(db, ctx, "webhook.delete", "webhook", id)


@router.get("/webhooks/deliveries")
def deliveries(ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "security.administer")
    urls = {h.id: h.url for h in db.scalars(select(Webhook))}
    return [{"id": d.id, "url": urls.get(d.webhook_id, "(removed)"), "event": d.event, "status": d.status,
             "attempts": d.attempts, "response_code": d.response_code, "error": d.error, "at": d.created_at}
            for d in db.scalars(select(Delivery).order_by(Delivery.created_at.desc()).limit(200))]


@router.post("/webhooks/deliveries/{id}/retry")
def retry(id: UUID, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "security.administer")
    row = db.get(Delivery, id, with_for_update=True)
    if row is None:
        raise not_found()
    row.status, row.next_at = "pending", now()
    return {"ok": True}


# --- the public API ---

class Caller:
    def __init__(self, tenant_id: UUID, key_id: UUID, user_id: UUID, sandbox: bool):
        self.tenant_id, self.key_id, self.user_id, self.sandbox = tenant_id, key_id, user_id, sandbox


def caller(*wanted: str):
    """Any one of the wanted scopes will do."""
    def check(authorization: Annotated[str, Header()] = "") -> Caller:
        refused = AppError(401, "unauthorised", "Give a valid API key as a Bearer token")
        token = authorization.removeprefix("Bearer ").strip()
        parts = token.split("_", 3)
        if len(parts) != 4 or parts[0] != "pk":
            raise refused
        try:
            tenant_id = UUID(hex=parts[2])
        except ValueError:
            raise refused from None
        with session_scope(tenant_id) as db:
            key = db.scalar(select(ApiKey).where(ApiKey.secret_hash == _digest(parts[3]), ApiKey.revoked_at.is_(None))
                            .with_for_update())
            tenant = db.get(Tenant, tenant_id)
            if key is None or tenant is None or tenant.status != "active":
                raise refused
            flags.require(db, "public_api")
            key.calls, key.last_used_at = key.calls + 1, now()
            db.execute(insert(ApiUsage).values(id=new_id(), created_at=now(), tenant_id=tenant_id, key_id=key.id,
                                               day=date.today(), calls=1)
                       .on_conflict_do_update(index_elements=["tenant_id", "key_id", "day"],
                                              set_={"calls": ApiUsage.calls + 1}))
            limit = settings.get(db, "api.requests_per_minute")
            out = Caller(tenant_id, key.id, key.created_by, key.sandbox)
            scopes = list(key.scopes)
        ratelimit.hit(f"api:{out.key_id}", limit, 60)
        if not set(wanted) & set(scopes):
            raise AppError(403, "forbidden", f"This key may not do that; it needs {wanted[0]}")
        return out

    return Depends(check)


@router.get("/public/products")
def public_products(who: Caller = caller("catalog:read"), channel_id: UUID | None = None, limit: int = 500,
                    offset: int = 0):
    with session_scope(who.tenant_id) as db:
        channel = channel_id and db.get(Channel, channel_id)
        rows = db.scalars(select(Product).where(Product.archived_at.is_(None)).order_by(Product.name, Product.id)
                          .limit(min(max(limit, 1), 500)).offset(max(offset, 0))).all()
        frees = [f for f in (orders._free(db, b) for b in _branch_ids(db)) if f is not None]
        return [{"id": p.id, "name": p.name, "sku": p.sku, "description": p.description,
                 "price": payments.money(db, who.tenant_id, pricing.price_for(
                     db, p, customer_group=channel.price_group if channel else None)),
                 "available": billing.plain(max(sum((f[p.id] for f in frees), 0), 0)) if p.track_stock else None}
                for p in rows]


def _branch_ids(db) -> list[UUID]:
    return list(db.scalars(select(Branch.id).where(Branch.archived_at.is_(None))))


@router.post("/public/orders", status_code=201)
def public_order(data: orders.OrderIn, who: Caller = caller("orders:write"),
                 idempotency_key: Annotated[str, Header(max_length=100)] = ""):
    """Send an `Idempotency-Key` header to make a retry safe: the first answer is given again."""
    digest = _digest(data.model_dump_json())
    with session_scope(who.tenant_id) as db:
        if idempotency_key:
            common.lock(db, f"idem:{who.key_id}:{idempotency_key}")  # two retries at once place one order
            before = db.scalar(select(Idempotent).where(Idempotent.key_id == who.key_id,
                                                        Idempotent.idempotency_key == idempotency_key))
            if before:
                if before.request_hash != digest:
                    raise AppError(409, "idempotency_mismatch", "That Idempotency-Key was used for a different order")
                return before.response
        order = orders.create(db, who.tenant_id, who.user_id, data, test=who.sandbox)
        out = jsonable_encoder(orders.show(db, order))
        if idempotency_key:
            db.add(Idempotent(tenant_id=who.tenant_id, key_id=who.key_id, idempotency_key=idempotency_key,
                              request_hash=digest, response=out))
        return out


@router.get("/public/orders/{id}")
def public_order_status(id: UUID, who: Caller = caller("orders:read", "orders:write")):
    with session_scope(who.tenant_id) as db:
        order = db.get(Order, id)
        if order is None or order.test != who.sandbox:
            raise not_found()
        return orders.show(db, order)
