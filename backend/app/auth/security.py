"""Tenant security rules, TOTP, sessions and login history."""
import ipaddress
import time
from uuid import UUID

import pyotp
from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.access import service as access
from app.audit import service as audit
from app.auth import service
from app.auth.models import Identity, LoginEvent, SessionRow
from app.core.context import Ctx
from app.core.errors import AppError, not_found
from app.settings_ import registry, service as settings

ADMIN = "security.administer"


def ip_allowed(db: Session, ip: str | None) -> bool:
    allow = settings.get(db, "security.ip_allowlist")
    if not allow:
        return True
    try:
        address = ipaddress.ip_address(ip or "")
    except ValueError:
        return False
    return any(address in ipaddress.ip_network(net) for net in allow)


def _check_allowlist(db: Session, ctx: Ctx, value: list[str]) -> None:
    try:
        networks = [ipaddress.ip_network(v) for v in value]
        address = ipaddress.ip_address(ctx.ip or "") if networks else None
    except ValueError:
        raise AppError(422, "validation_error", "Enter networks such as 203.0.113.0/24") from None
    if networks and not any(address in n for n in networks):
        raise AppError(422, "would_lock_you_out", "This list does not include your current address")


def _check_mfa_required(db: Session, ctx: Ctx, value: bool) -> None:
    if value and not db.get(Identity, ctx.user_id).mfa_enabled:
        raise AppError(422, "enrol_first", "Set up two-step sign-in for yourself first")


registry.define("security.mfa_required", bool, False, ["tenant"], ADMIN, _check_mfa_required)
registry.define("security.email_sign_in", bool, False, ["tenant"], ADMIN)
registry.define("security.idle_minutes", int, service.IDLE_MINUTES, ["tenant"], ADMIN,
                lambda db, ctx, v: _between(v, 5, 1440))
registry.define("security.ip_allowlist", list[str], [], ["tenant"], ADMIN, _check_allowlist)


def _between(value: int, low: int, high: int) -> None:
    if not low <= value <= high:
        raise AppError(422, "validation_error", f"Choose a value between {low} and {high}")


def use_totp(db: Session, identity: Identity, code: str | None) -> bool:
    """Accept a current code once: each 30-second step can be used only one time."""
    totp = pyotp.TOTP(identity.mfa_secret)
    now_step = int(time.time()) // 30
    for step in (now_step - 1, now_step, now_step + 1):
        if code and pyotp.utils.strings_equal(code, totp.at(step * 30)):
            return db.execute(update(Identity).where(
                Identity.user_id == identity.user_id,
                or_(Identity.mfa_last_step.is_(None), Identity.mfa_last_step < step),
            ).values(mfa_last_step=step)).rowcount == 1
    return False


def mfa_setup(db: Session, ctx: Ctx, password: str, email: str) -> dict:
    identity = service.confirm_password(db, ctx.user_id, password)
    if identity.mfa_enabled:
        raise AppError(409, "mfa_already_on", "Two-step sign-in is already on")
    identity.mfa_secret = pyotp.random_base32()
    uri = pyotp.TOTP(identity.mfa_secret).provisioning_uri(name=email, issuer_name="POS platform")
    return {"secret": identity.mfa_secret, "uri": uri}


def mfa_confirm(db: Session, ctx: Ctx, code: str) -> None:
    identity = db.get(Identity, ctx.user_id)
    if not identity.mfa_secret or not use_totp(db, identity, code):
        raise AppError(400, "wrong_code", "That code is not correct")
    identity.mfa_enabled = True
    _record(db, ctx, "user.mfa_on")


def mfa_disable(db: Session, ctx: Ctx, password: str, code: str) -> None:
    identity = service.confirm_password(db, ctx.user_id, password)
    if settings.get(db, "security.mfa_required"):
        raise AppError(409, "mfa_required_by_business", "Your business requires two-step sign-in")
    if not identity.mfa_enabled or not use_totp(db, identity, code):
        raise AppError(400, "wrong_code", "That code is not correct")
    identity.mfa_enabled, identity.mfa_secret = False, None
    _record(db, ctx, "user.mfa_off")


def _record(db, ctx, action, entity_id: UUID | None = None):
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action=action, entity_type="user",
                 entity_id=entity_id or ctx.user_id, ip=ctx.ip)


def sessions(db: Session, ctx: Ctx) -> list[dict]:
    rows = db.scalars(select(SessionRow).where(SessionRow.user_id == ctx.user_id, SessionRow.revoked_at.is_(None))
                      .order_by(SessionRow.last_seen_at.desc()))
    return [{"id": s.id, "ip": s.ip, "user_agent": s.user_agent, "created_at": s.created_at,
             "last_seen_at": s.last_seen_at, "current": s.id == ctx.session_id} for s in rows]


def revoke(db: Session, ctx: Ctx, session_id: UUID) -> None:
    row = db.get(SessionRow, session_id)
    # sessions is a global table: the tenant check here is the only wall
    if row is None or row.tenant_id != ctx.tenant_id:
        raise not_found()
    if row.user_id != ctx.user_id and not access.can(db, ctx, ADMIN):
        raise not_found()
    service.revoke_sessions(db, user_id=row.user_id, session_id=row.id)
    _record(db, ctx, "session.revoke", row.user_id)


def events(db: Session, ctx: Ctx) -> list[dict]:
    access.require(db, ctx, "security.view")
    rows = db.scalars(select(LoginEvent).where(LoginEvent.tenant_id == ctx.tenant_id)
                      .order_by(LoginEvent.id.desc()).limit(200))
    return [{"at": e.created_at, "email": e.email, "success": e.success, "reason": e.reason, "ip": e.ip,
             "user_agent": e.user_agent} for e in rows]
