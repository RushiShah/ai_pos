import base64
import hashlib
import secrets
from datetime import timedelta
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.access import service as access
from app.audit import service as audit
from app.auth import passwords, schemas
from app.auth.models import Identity, LoginEvent, SessionRow
from app.core import ratelimit
from app.core.db import session_scope, set_tenant
from app.core.errors import AppError
from app.core.ids import new_id
from app.core.model import now
from app.org.defaults import create_defaults
from app.settings_ import service as settings
from app.tenants.models import Tenant
from app.users.models import User

IDLE_MINUTES = 30
MAX_FAILURES = 5


def new_token() -> str:
    return secrets.token_urlsafe(32)


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def start_session(db: Session, user_id: UUID, tenant_id: UUID, ip, user_agent) -> tuple[str, str]:
    token, csrf = new_token(), new_token()
    db.add(SessionRow(user_id=user_id, tenant_id=tenant_id, token_hash=digest(token),
                      csrf_token=csrf, ip=ip, user_agent=user_agent))
    return token, csrf


def signup(data: schemas.Signup, ip, user_agent) -> tuple[str, str, User, Tenant]:
    ratelimit.hit(f"signup:{ip}", 20)
    taken = AppError(409, "email_taken", "An account with this email already exists")
    tenant_id, user_id = new_id(), new_id()
    try:
        with session_scope(tenant_id) as db:
            if db.scalar(select(Identity.user_id).where(Identity.email == data.email)):
                raise taken
            tenant = Tenant(id=tenant_id, name=data.business_name, country=data.country,
                            currency=data.currency, locale=data.locale, timezone=data.timezone,
                            business_type=data.business_type)
            db.add(tenant)
            db.flush()
            user = User(id=user_id, tenant_id=tenant_id, email=data.email, name=data.owner_name)
            db.add(user)
            db.add(Identity(user_id=user_id, tenant_id=tenant_id, email=data.email,
                            password_hash=passwords.hash_password(data.password)))
            db.flush()
            create_defaults(db, tenant_id, data.business_name, data.timezone)
            access.seed_templates(db, tenant_id)
            access.assign(db, tenant_id, user_id, access.role_by_name(db, "Owner").id)
            audit.record(db, tenant_id=tenant_id, actor_id=user_id, action="tenant.create",
                         entity_type="tenant", entity_id=tenant_id, after={"name": tenant.name}, ip=ip)
            token, csrf = start_session(db, user_id, tenant_id, ip, user_agent)
            db.add(LoginEvent(tenant_id=tenant_id, user_id=user_id, email=data.email, success=True,
                              reason="signup", ip=ip, user_agent=user_agent))
    except IntegrityError:
        # two sign-ups raced on the same email
        raise taken from None
    return token, csrf, user, tenant


def login(data: schemas.Login, ip, user_agent) -> tuple[str, str, User, Tenant]:
    from app.auth import security  # security builds on this module

    key = f"login:{data.email}"
    ratelimit.hit(key, MAX_FAILURES, code="locked")
    result, error = None, AppError(401, "invalid_credentials", "Email or password is incorrect")
    with session_scope() as db:
        identity = db.scalar(select(Identity).where(Identity.email == data.email))
        ok = passwords.verify(identity.password_hash if identity else None, data.password)
        if ok:
            set_tenant(db, identity.tenant_id)
            if identity.mfa_enabled and not security.use_totp(db, identity, data.totp):
                error = AppError(401, "mfa_required", "Enter the code from your authenticator app")
            else:
                try:
                    result = open_session(db, identity, ip, user_agent)
                except AppError as e:
                    error = e
        if result is None:
            db.add(LoginEvent(tenant_id=identity.tenant_id if identity else None,
                              user_id=identity.user_id if identity else None, email=data.email, success=False,
                              reason=error.code if ok else "bad_credentials", ip=ip, user_agent=user_agent))
    if result is None:
        raise error
    ratelimit.clear(key)
    return result


def open_session(db: Session, identity: Identity, ip, user_agent, reason: str | None = None):
    """Start a session for a proven identity, if the user, business and network allow it."""
    from app.auth import security

    set_tenant(db, identity.tenant_id)
    user = db.get(User, identity.user_id)
    tenant = db.get(Tenant, identity.tenant_id)
    if user.status != "active":
        raise AppError(401, "invalid_credentials", "Email or password is incorrect")
    if tenant.status != "active":
        raise tenant_inactive()
    if not security.ip_allowed(db, ip):
        raise AppError(403, "ip_blocked", "Sign-in is not allowed from this network")
    token, csrf = start_session(db, user.id, tenant.id, ip, user_agent)
    db.add(LoginEvent(tenant_id=tenant.id, user_id=user.id, email=identity.email, success=True, reason=reason,
                      ip=ip, user_agent=user_agent))
    return token, csrf, user, tenant


def tenant_inactive() -> AppError:
    return AppError(403, "tenant_inactive", "This business account is not active")


# what a user may still reach before setting up required two-step sign-in
ENROLMENT_PATHS = ("/auth/me", "/auth/logout", "/me/mfa/")


def resolve(token: str, ip: str | None, path: str) -> SessionRow | None:
    """Return the live session for a cookie token and mark it used."""
    from app.auth import security

    with session_scope() as db:
        row = db.scalar(select(SessionRow).where(SessionRow.token_hash == digest(token)))
        if row is None or row.revoked_at:
            return None
        set_tenant(db, row.tenant_id)
        idle = timedelta(minutes=settings.get(db, "security.idle_minutes"))
        user = db.get(User, row.user_id)
        if user is None or user.status != "active" or now() - row.last_seen_at > idle:
            return None
        if db.get(Tenant, row.tenant_id).status != "active":
            raise tenant_inactive()
        if not security.ip_allowed(db, ip):
            raise AppError(403, "ip_blocked", "Access is not allowed from this network")
        if (settings.get(db, "security.mfa_required") and not db.get(Identity, row.user_id).mfa_enabled
                and not any(part in path for part in ENROLMENT_PATHS)):
            raise AppError(403, "mfa_enrolment_required", "Set up two-step sign-in to continue")
        row.last_seen_at = now()
    return row


def revoke_sessions(db: Session, *, user_id: UUID, session_id: UUID | None = None) -> int:
    query = update(SessionRow).where(SessionRow.user_id == user_id, SessionRow.revoked_at.is_(None))
    if session_id:
        query = query.where(SessionRow.id == session_id)
    return db.execute(query.values(revoked_at=now())).rowcount


def confirm_password(db: Session, user_id: UUID, password: str) -> Identity:
    """Re-check the password before a sensitive change."""
    ratelimit.hit(f"confirm:{user_id}", MAX_FAILURES, code="locked")
    identity = db.get(Identity, user_id)
    if not passwords.verify(identity.password_hash, password):
        raise AppError(403, "wrong_password", "Password is incorrect")
    ratelimit.clear(f"confirm:{user_id}")
    return identity


def set_pin(db: Session, ctx, pin: str, password: str) -> None:
    confirm_password(db, ctx.user_id, password).pin_hash = passwords.hash_password(pin)
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action="user.set_pin",
                 entity_type="user", entity_id=ctx.user_id, ip=ctx.ip)


def check_pin(db: Session, tenant_id: UUID, email: str, pin: str) -> UUID | None:
    """The active user of this tenant who owns the email and PIN."""
    identity = db.scalar(select(Identity).where(Identity.email == email, Identity.tenant_id == tenant_id))
    ok = passwords.verify(identity.pin_hash if identity else None, pin)
    if not ok or db.get(User, identity.user_id).status != "active":
        return None
    return identity.user_id


TILL_ITERATIONS = 600_000


def set_till_pin(db: Session, ctx, pin: str, password: str) -> None:
    """A till checks this PIN offline, so it is kept in a form a browser can verify (PBKDF2)."""
    identity = confirm_password(db, ctx.user_id, password)
    salt = secrets.token_bytes(16)
    derived = hashlib.pbkdf2_hmac("sha256", pin.encode(), salt, TILL_ITERATIONS)
    identity.till_pin = {"salt": base64.b64encode(salt).decode(), "hash": base64.b64encode(derived).decode(),
                         "iterations": TILL_ITERATIONS}
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action="user.set_till_code",
                 entity_type="user", entity_id=ctx.user_id, ip=ctx.ip)


def check_till_pin(db: Session, user_id: UUID, pin: str) -> bool:
    stored = till_verifier(db, user_id)
    if not stored:
        return False
    derived = hashlib.pbkdf2_hmac("sha256", pin.encode(), base64.b64decode(stored["salt"]), stored["iterations"])
    return secrets.compare_digest(derived, base64.b64decode(stored["hash"]))


def till_verifier(db: Session, user_id: UUID) -> dict | None:
    return db.get(Identity, user_id).till_pin
