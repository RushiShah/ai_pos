from fastapi import APIRouter, Depends, Request, Response

from app.auth import recovery, schemas, service
from app.auth.deps import COOKIE, CurrentCtx, Db, client_ip, current_session
from app.core.config import settings
from app.tenants.models import Tenant
from app.users.models import User

router = APIRouter(prefix="/auth", tags=["auth"])


def _me(user: User, tenant: Tenant, csrf: str) -> schemas.Me:
    return schemas.Me(
        user=schemas.UserOut(id=str(user.id), email=user.email, name=user.name),
        tenant=schemas.TenantOut(id=str(tenant.id), name=tenant.name, country=tenant.country,
                                 currency=tenant.currency, locale=tenant.locale, timezone=tenant.timezone),
        csrf_token=csrf,
    )


def _signed_in(response: Response, result) -> schemas.Me:
    token, csrf, user, tenant = result
    response.set_cookie(COOKIE, token, httponly=True, samesite="lax", secure=settings.production, path="/")
    return _me(user, tenant, csrf)


@router.post("/signup", status_code=201)
def signup(data: schemas.Signup, request: Request, response: Response) -> schemas.Me:
    return _signed_in(response, service.signup(data, client_ip(request), request.headers.get("user-agent")))


@router.post("/login")
def login(data: schemas.Login, request: Request, response: Response) -> schemas.Me:
    return _signed_in(response, service.login(data, client_ip(request), request.headers.get("user-agent")))


@router.post("/logout", status_code=204)
def logout(ctx: CurrentCtx, db: Db, response: Response):
    service.revoke_sessions(db, user_id=ctx.user_id, session_id=ctx.session_id)
    response.delete_cookie(COOKIE, path="/")


@router.get("/me")
def me(ctx: CurrentCtx, db: Db, row=Depends(current_session)) -> schemas.Me:
    return _me(db.get(User, ctx.user_id), db.get(Tenant, ctx.tenant_id), row.csrf_token)


@router.post("/accept-invite", status_code=204)
def accept_invite(data: schemas.NewPassword, request: Request):
    recovery.set_password(data.token, data.password, "invite", client_ip(request))


@router.post("/forgot-password", status_code=202)
def forgot_password(data: schemas.EmailOnly, request: Request):
    recovery.forgot(data.email, client_ip(request))


@router.post("/reset-password", status_code=204)
def reset_password(data: schemas.NewPassword, request: Request):
    recovery.set_password(data.token, data.password, "reset", client_ip(request))
