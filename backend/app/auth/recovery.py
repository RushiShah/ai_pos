import os

from sqlalchemy import select

from app.audit import service as audit
from app.auth import passwords, security, service, tokens
from app.auth.models import Identity
from app.core import ratelimit
from app.core.errors import AppError
from app.core.db import session_scope, set_tenant
from app.providers import registry
from app.settings_ import service as settings
from app.users.models import User

WEB_URL = os.environ.get("WEB_URL", "http://localhost:3000").rstrip("/")


def forgot(email: str, ip) -> None:
    ratelimit.hit(f"forgot:{ip}", 20)
    token = None
    with session_scope() as db:
        identity = db.scalar(select(Identity).where(Identity.email == email))
        if identity:
            set_tenant(db, identity.tenant_id)
            if db.get(User, identity.user_id).status == "active":
                token = tokens.issue(db, identity.user_id, identity.tenant_id, "reset")
    if token:
        registry.email().send(email, "Reset your password",
                              f"Set a new password: {WEB_URL}/reset-password?token={token}")


def set_password(token: str, password: str, kind: str, ip) -> None:
    with session_scope() as db:
        row = tokens.redeem(db, token, kind)
        set_tenant(db, row.tenant_id)
        user = db.get(User, row.user_id)
        identity = db.get(Identity, row.user_id)
        # an invitation must not revive a deactivated account
        expected = "invited" if kind == "invite" else "active"
        if user.status != expected:
            tokens.invalid()
        identity.password_hash = passwords.hash_password(password)
        user.status = "active"
        service.revoke_sessions(db, user_id=user.id)
        audit.record(db, tenant_id=row.tenant_id, actor_id=user.id, action=f"user.{kind}_password",
                     entity_type="user", entity_id=user.id, ip=ip)
        email = user.email
    ratelimit.clear(f"login:{email}")


def send_sign_in_link(email: str, ip) -> None:
    """Answers the same whether or not the address exists or the business allows it."""
    ratelimit.hit(f"signin-link:{ip}", 20)
    token = None
    with session_scope() as db:
        identity = db.scalar(select(Identity).where(Identity.email == email))
        if identity:
            set_tenant(db, identity.tenant_id)
            if settings.get(db, "security.email_sign_in") and db.get(User, identity.user_id).status == "active":
                token = tokens.issue(db, identity.user_id, identity.tenant_id, "signin")
    if token:
        registry.email().send(email, "Your sign-in link",
                              f"Your sign-in link works once, for 15 minutes: {WEB_URL}/email-sign-in?token={token}")


def use_sign_in_link(token: str, totp: str | None, ip, user_agent):
    ratelimit.hit(f"signin-use:{ip}", 20)
    # a wrong code raises, which rolls the token back so it can be tried again
    with session_scope() as db:
        row = tokens.redeem(db, token, "signin")
        set_tenant(db, row.tenant_id)
        identity = db.get(Identity, row.user_id)
        if not settings.get(db, "security.email_sign_in"):
            tokens.invalid()
        if identity.mfa_enabled and not security.use_totp(db, identity, totp):
            raise AppError(401, "mfa_required", "Enter the code from your authenticator app")
        return service.open_session(db, identity, ip, user_agent, "email_link")

