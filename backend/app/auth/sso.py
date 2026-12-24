"""SIMULATED single sign-on: it trusts whatever email it is given, so it is off unless SSO_MOCK=1
and never runs in production."""
import secrets

from sqlalchemy import select

from app.auth import service
from app.auth.models import Identity
from app.core.config import settings
from app.core.db import session_scope
from app.core.errors import AppError, not_found
from app.core.ratelimit import _redis


def enabled() -> bool:
    return settings.sso_mock and not settings.production


def _enabled() -> None:
    if not enabled():
        raise not_found()


def start(email: str) -> str:
    _enabled()
    code = secrets.token_urlsafe(32)
    _redis.set(f"sso:{code}", email.lower(), ex=300)
    return f"/api/v1/auth/sso/mock/callback?code={code}"


def callback(code: str, ip, user_agent):
    _enabled()
    email = _redis.getdel(f"sso:{code}")
    if email is None:
        raise AppError(400, "invalid_token", "This sign-in link is no longer valid")
    with session_scope() as db:
        identity = db.scalar(select(Identity).where(Identity.email == email.decode()))
        if identity is None or identity.mfa_enabled:
            raise AppError(401, "invalid_credentials", "Single sign-on is not available for this account")
        result = service.open_session(db, identity, ip, user_agent, reason="sso_simulated")
    return result
