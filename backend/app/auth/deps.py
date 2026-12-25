import os
import secrets
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.auth import service
from app.core import ratelimit
from app.core.context import Ctx
from app.core.db import session_scope
from app.core.errors import AppError

COOKIE = "pos_session"
TENANT_PER_MINUTE = int(os.environ.get("TENANT_REQUESTS_PER_MINUTE", "3000"))
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def current_session(request: Request):
    token = request.cookies.get(COOKIE)
    row = service.resolve(token, client_ip(request), request.url.path) if token else None
    if row is None:
        raise AppError(401, "not_signed_in", "Please sign in")
    if request.method not in SAFE_METHODS and not secrets.compare_digest(
        request.headers.get("x-csrf-token", "").encode(), row.csrf_token.encode()
    ):
        raise AppError(403, "csrf_failed", "Your session could not be verified. Reload and try again.")
    return row


def current_ctx(request: Request, row=Depends(current_session)) -> Ctx:
    # one busy business must not crowd out the others
    ratelimit.hit(f"tenant:{row.tenant_id}", TENANT_PER_MINUTE, 60)
    return Ctx(tenant_id=row.tenant_id, user_id=row.user_id, session_id=row.id, ip=client_ip(request))


CurrentCtx = Annotated[Ctx, Depends(current_ctx)]


def tenant_db(ctx: CurrentCtx) -> Iterator[Session]:
    with session_scope(ctx.tenant_id) as db:
        yield db


# scope="function" commits before the response is sent
Db = Annotated[Session, Depends(tenant_db, scope="function")]
