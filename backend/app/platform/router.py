"""The operator's console, and the owner's say over when the operator may look."""
import hashlib
import os
import secrets
from datetime import timedelta
from decimal import Decimal
from typing import Literal
from uuid import UUID

import redis
from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text

from app.access import service as access
from app.audit import service as audit
from app.audit.models import AuditEvent
from app.auth import passwords
from app.auth.deps import SAFE_METHODS, CurrentCtx, Db, client_ip
from app.core import monitoring, ratelimit
from app.core.config import settings
from app.core.db import session_scope
from app.core.errors import AppError, not_found
from app.core.model import now
from app.integrations.models import Delivery
from app.notify.models import Message
from app.platform import flags
from app.platform.models import Admin, AdminSession, Flag, PlatformEvent, PlatformSetting, SupportGrant, Ticket
from app.sales.models import Sale
from app.subscriptions import service as subscriptions
from app.subscriptions.models import PlanOverride
from app.tenants import cli as tenant_cli
from app.tenants.models import Tenant
from app.users.models import User

router = APIRouter(tags=["platform"])
COOKIE = "platform_session"
PATH = "/api/v1/platform"


class Login(BaseModel):
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)


class Grant(BaseModel):
    hours: int = Field(ge=1, le=72)
    reason: str = Field(min_length=3, max_length=500)


class Status(BaseModel):
    status: Literal["active", "suspended"]


class PlanIn(BaseModel):
    monthly: Decimal | None = Field(None, ge=0, max_digits=12, decimal_places=2)
    annual: Decimal | None = Field(None, ge=0, max_digits=12, decimal_places=2)
    limits: dict[str, int] = {}


class FlagIn(BaseModel):
    enabled: bool


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def operator(request: Request) -> Admin:
    token = request.cookies.get(COOKIE, "")
    refused = AppError(401, "not_signed_in", "Please sign in")
    with session_scope() as db:
        session = token and db.scalar(select(AdminSession).where(AdminSession.token_hash == _digest(token),
                                                                 AdminSession.expires_at > now()))
        admin = session and db.get(Admin, session.admin_id)
        if not admin or admin.disabled:
            raise refused
        if request.method not in SAFE_METHODS and not secrets.compare_digest(
                request.headers.get("x-csrf-token", "").encode(), session.csrf_token.encode()):
            raise AppError(403, "csrf_failed", "Your session could not be verified. Reload and try again.")
        return admin


Operator = Depends(operator)


def _log(db, admin: Admin, action: str, tenant: UUID | None = None, **detail) -> None:
    db.add(PlatformEvent(admin_id=admin.id, action=action, tenant=tenant, detail=detail))


@router.post("/platform/login")
def login(data: Login, request: Request, response: Response):
    email = data.email.strip().lower()
    key = f"platform-login:{email}"
    ratelimit.hit(key, 5, code="locked")
    ratelimit.hit(f"platform-ip:{client_ip(request)}", 20)
    with session_scope() as db:
        admin = db.scalar(select(Admin).where(Admin.email == email))
        if not passwords.verify(admin and admin.password_hash, data.password) or admin.disabled:
            raise AppError(401, "invalid_credentials", "Email or password is incorrect")
        token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        db.add(AdminSession(admin_id=admin.id, token_hash=_digest(token), csrf_token=csrf,
                            expires_at=now() + timedelta(hours=8)))
        _log(db, admin, "admin.login")
    ratelimit.clear(key)
    response.set_cookie(COOKIE, token, httponly=True, samesite="strict", secure=settings.production, path=PATH)
    return {"email": email, "csrf_token": csrf}


@router.get("/platform/me")
def me(request: Request, admin: Admin = Operator):
    with session_scope() as db:
        session = db.scalar(select(AdminSession).where(
            AdminSession.token_hash == _digest(request.cookies.get(COOKIE, ""))))
        return {"email": admin.email, "csrf_token": session.csrf_token}


@router.post("/platform/logout")
def logout(request: Request, response: Response, admin: Admin = Operator):
    with session_scope() as db:
        session = db.scalar(select(AdminSession).where(
            AdminSession.token_hash == _digest(request.cookies.get(COOKIE, ""))))
        session.expires_at = now()
    response.delete_cookie(COOKIE, path=PATH)
    return {"ok": True}


def _tenant_ids() -> list[UUID]:
    with session_scope() as db:  # sign-in records are the one tenant list readable without a tenant
        return list(db.scalars(text("SELECT DISTINCT tenant_id FROM identities")))


@router.get("/platform/tenants")
def tenants(search: str = Query("", max_length=100), limit: int = Query(25, ge=1, le=100),
            offset: int = Query(0, ge=0), admin: Admin = Operator):
    """Who is on the platform and how much they use, a page at a time. None of their records."""
    with session_scope() as db:
        db.execute(text("SELECT set_config('app.operator', 'on', true)"))
        query = select(Tenant.id).order_by(Tenant.name, Tenant.id).limit(limit).offset(offset)
        if search.strip():
            query = query.where(Tenant.name.icontains(search.strip(), autoescape=True))
        ids = list(db.scalars(query))
    out = []
    for tenant_id in ids:
        with session_scope(tenant_id) as db:
            tenant = db.get(Tenant, tenant_id)
            row = subscriptions.get(db, tenant_id)
            out.append({"id": tenant.id, "name": tenant.name, "country": tenant.country, "status": tenant.status,
                        "since": tenant.created_at, "plan": row.plan, "subscription": subscriptions.status(row),
                        "usage": subscriptions.usage(db)})
    return out


def _exists(tenant_id: UUID) -> None:
    with session_scope(tenant_id) as db:
        if db.get(Tenant, tenant_id) is None:
            raise not_found()


@router.post("/platform/tenants/{id}/status")
def set_status(id: UUID, data: Status, admin: Admin = Operator):
    _exists(id)
    try:
        tenant_cli.set_status(id, data.status)
    except SystemExit as error:
        raise AppError(409, "closed", str(error)) from None
    with session_scope() as db:
        _log(db, admin, f"tenant.{data.status}", id)
    return {"ok": True}


def _grant(db) -> SupportGrant | None:
    return db.scalar(select(SupportGrant).where(SupportGrant.revoked_at.is_(None), SupportGrant.expires_at > now())
                     .order_by(SupportGrant.expires_at.desc()).limit(1))


@router.get("/platform/tenants/{id}/support-view")
def support_view(id: UUID, admin: Admin = Operator):
    _exists(id)
    with session_scope(id) as db:
        grant = _grant(db)
        if grant is None:
            raise AppError(403, "no_support_access", "This business has not granted support access")
        audit.record(db, tenant_id=id, actor_id=None, action="support.view", entity_type="tenant", entity_id=id,
                     after={"operator": admin.email, "reason": grant.reason})
        since = now() - timedelta(days=30)
        recent = db.scalars(select(AuditEvent).order_by(AuditEvent.id.desc()).limit(50))
        out = {"reason": grant.reason, "expires_at": grant.expires_at,
               "users": db.scalar(select(func.count(User.id))),
               "sales_30_days": db.scalar(select(func.count(Sale.id)).where(Sale.sold_at >= since)),
               "flagged_sales_30_days": db.scalar(select(func.count(Sale.id)).where(
                   Sale.sold_at >= since, func.cardinality(Sale.flags) > 0)),
               # what was done and when, not the figures or people involved
               "recent_activity": [{"at": e.created_at, "action": e.action} for e in recent]}
    with session_scope() as db:
        _log(db, admin, "support.view", id)
    return out


@router.get("/platform/audit")
def platform_audit(admin: Admin = Operator):
    with session_scope() as db:
        return [{"at": e.created_at, "action": e.action, "tenant": e.tenant, "detail": e.detail}
                for e in db.scalars(select(PlatformEvent).order_by(PlatformEvent.id.desc()).limit(500))]


@router.get("/platform/plans")
def get_plans(admin: Admin = Operator):
    with session_scope() as db:
        return subscriptions.plans(db)


@router.put("/platform/plans/{key}")
def put_plan(key: Literal["starter", "growth", "business"], data: PlanIn, admin: Admin = Operator):
    with session_scope() as db:
        known = subscriptions.plan(db, key)["limits"]
        if set(data.limits) - set(known) or any(v < 0 for v in data.limits.values()):
            raise AppError(422, "validation_error", "Limits are " + ", ".join(known) + ", none below zero")
        row = db.get(PlanOverride, key) or PlanOverride(key=key, data={})
        changes = data.model_dump(mode="json", exclude_none=True, exclude={"limits"})
        row.data = row.data | changes | {"limits": row.data.get("limits", {}) | data.limits}
        db.add(row)
        _log(db, admin, "plan.change", detail_key=key, changes=data.model_dump(mode="json"))
    return {"ok": True}


@router.get("/platform/flags")
def get_flags(admin: Admin = Operator):
    with session_scope() as db:
        return [{"key": key, "name": name, "enabled": flags.on(db, key)} for key, name in flags.FLAGS.items()]


@router.put("/platform/flags/{key}")
def put_flag(key: str, data: FlagIn, admin: Admin = Operator):
    if key not in flags.FLAGS:
        raise not_found()
    with session_scope() as db:
        row = db.get(Flag, key) or Flag(key=key)
        row.enabled = data.enabled
        db.add(row)
        _log(db, admin, "flag.change", flag=key, enabled=data.enabled)
    return {"ok": True}


@router.get("/platform/health")
def health(admin: Admin = Operator):
    out = {"database": "ok", "redis": "ok"}
    try:
        redis.Redis.from_url(settings.redis_url, socket_timeout=2).ping()
    except redis.RedisError:
        out["redis"] = "unreachable"
    waiting = failed = 0
    ids = _tenant_ids()
    for tenant_id in ids:
        with session_scope(tenant_id) as db:
            waiting += db.scalar(select(func.count(Delivery.id)).where(Delivery.status.in_(("pending", "retrying"))))
            failed += db.scalar(select(func.count(Message.id)).where(Message.status == "failed"))
    return out | {"businesses": len(ids), "webhooks_waiting": waiting, "messages_failed": failed,
                  "recent_errors": monitoring.recent()}


# --- settings every business sees ---

SETTINGS = ("support_email", "announcement")


class PlatformSettings(BaseModel):
    support_email: str | None = Field(None, max_length=200)
    announcement: str | None = Field(None, max_length=500)


def _settings(db) -> dict:
    stored = {s.key: s.value for s in db.scalars(select(PlatformSetting))}
    return {key: stored.get(key, "") for key in SETTINGS}


@router.get("/platform/settings")
def get_settings(admin: Admin = Operator):
    simulated = lambda name: "simulated" if name == "mock" else name  # noqa: E731
    with session_scope() as db:
        return _settings(db) | {"providers": {
            "payments": simulated(settings.payment_provider), "tax": simulated(settings.tax_provider),
            "email": "simulated", "sms": "simulated",
            "files": "S3" if os.environ.get("S3_BUCKET") else "local disk"}}


@router.put("/platform/settings")
def put_settings(data: PlatformSettings, admin: Admin = Operator):
    with session_scope() as db:
        for key, value in data.model_dump(exclude_none=True).items():
            row = db.get(PlatformSetting, key) or PlatformSetting(key=key)
            row.value = value.strip()
            db.add(row)
        _log(db, admin, "settings.change", **data.model_dump(exclude_none=True))
    return {"ok": True}


# --- support tickets ---

class TicketIn(BaseModel):
    subject: str = Field(min_length=3, max_length=200)
    message: str = Field(min_length=1, max_length=4000)


class Reply(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    close: bool = False


def _ticket(t: Ticket) -> dict:
    return {"id": t.id, "tenant_id": t.tenant_id, "subject": t.subject, "status": t.status,
            "messages": t.messages, "opened_at": t.created_at}


def _say(ticket: Ticket, who: str, text: str) -> None:
    if len(ticket.messages) >= 200:
        raise AppError(409, "conflict", "This ticket is full. Open a new one.")
    ticket.messages = [*ticket.messages, {"from": who, "text": text, "at": now().isoformat()}]


@router.get("/platform/tickets")
def waiting_tickets(admin: Admin = Operator):
    with session_scope() as db:
        db.execute(text("SELECT set_config('app.operator', 'on', true)"))
        rows = [_ticket(t) for t in db.scalars(select(Ticket).where(Ticket.status != "closed")
                                               .order_by(Ticket.created_at).limit(200))]
    for row in rows:
        with session_scope(row["tenant_id"]) as db:
            row["business"] = db.get(Tenant, row["tenant_id"]).name
    return rows


@router.post("/platform/tickets/{tenant_id}/{id}/reply")
def answer(tenant_id: UUID, id: UUID, data: Reply, admin: Admin = Operator):
    with session_scope(tenant_id) as db:
        ticket = db.get(Ticket, id, with_for_update=True)
        if ticket is None:
            raise not_found()
        _say(ticket, "support", data.message)
        ticket.status = "closed" if data.close else "answered"
    with session_scope() as db:
        _log(db, admin, "support.reply", tenant_id)
    return {"ok": True}


@router.get("/support/notice")
def notice(ctx: CurrentCtx, db: Db):
    return _settings(db)


@router.get("/support/tickets")
def my_tickets(ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "tenant.view")
    return [_ticket(t) for t in db.scalars(select(Ticket).order_by(Ticket.created_at.desc()).limit(100))]


@router.post("/support/tickets", status_code=201)
def open_ticket(data: TicketIn, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "tenant.view")
    ratelimit.hit(f"ticket:{ctx.tenant_id}", 20, 3600)
    ticket = Ticket(tenant_id=ctx.tenant_id, subject=data.subject, status="open", opened_by=ctx.user_id, messages=[])
    _say(ticket, "you", data.message)
    db.add(ticket)
    db.flush()
    return _ticket(ticket)


@router.post("/support/tickets/{id}/reply")
def follow_up(id: UUID, data: Reply, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "tenant.view")
    ticket = db.get(Ticket, id, with_for_update=True)
    if ticket is None:
        raise not_found()
    _say(ticket, "you", data.message)
    ticket.status = "closed" if data.close else "open"
    db.flush()
    return _ticket(ticket)


# --- the owner's side ---

@router.get("/support-access")
def access_state(ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "tenant.administer")
    grant = _grant(db)
    return {"granted": grant and {"reason": grant.reason, "expires_at": grant.expires_at}}


@router.post("/support-access", status_code=201)
def grant_access(data: Grant, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "tenant.administer")
    row = SupportGrant(tenant_id=ctx.tenant_id, granted_by=ctx.user_id, reason=data.reason,
                       expires_at=now() + timedelta(hours=data.hours))
    db.add(row)
    db.flush()
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action="support.grant", entity_type="tenant",
                 entity_id=ctx.tenant_id, after={"hours": data.hours, "reason": data.reason}, ip=ctx.ip)
    return {"expires_at": row.expires_at}


@router.delete("/support-access")
def revoke_access(ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "tenant.administer")
    for row in db.scalars(select(SupportGrant).where(SupportGrant.revoked_at.is_(None))):
        row.revoked_at = now()
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action="support.revoke", entity_type="tenant",
                 entity_id=ctx.tenant_id, ip=ctx.ip)
    return {"ok": True}
