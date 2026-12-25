from datetime import timedelta
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.access import catalog, service as access
from app.approvals.models import Approval
from app.audit import service as audit
from app.auth import service as auth
from app.notify import service as notify
from app.core import ratelimit
from app.core.context import Ctx
from app.core.errors import AppError, not_found
from app.core.model import now

LIFETIME = timedelta(minutes=10)


def _scope(approval: Approval):
    return access.Scope(approval.scope_type, approval.scope_id) if approval.scope_id else None


def _record(db, ctx, approval, verb, actor):
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=actor, action=f"approval.{verb}", entity_type="approval",
                 entity_id=approval.id, after={"action": approval.action, "payload": approval.payload,
                                               "requester_id": approval.requester_id}, ip=ctx.ip)


def request(db: Session, ctx: Ctx, action: str, permission: str, scope: access.Scope | None,
            payload: dict) -> Approval:
    if permission not in catalog.all_permissions():
        raise AppError(422, "validation_error", "Unknown permission")
    approval = Approval(tenant_id=ctx.tenant_id, requester_id=ctx.user_id, action=action, permission=permission,
                        scope_type=scope.type if scope else "tenant", scope_id=scope.id if scope else None,
                        payload=payload, expires_at=now() + LIFETIME)
    db.add(approval)
    db.flush()
    _record(db, ctx, approval, "request", ctx.user_id)
    notify.staff(db, ctx.tenant_id, "approvals.approve", "approval", "Approval waiting", f"Someone asks to {action}",
                 link="/approvals", branch_id=scope.id if scope and scope.type == "branch" else None, but=ctx.user_id)
    return approval


def decide(db: Session, ctx: Ctx, approval_id: UUID, approve: bool, approver_email: str, pin: str) -> Approval:
    approval = db.get(Approval, approval_id, with_for_update=True)
    if approval is None:
        raise not_found()
    if approval.status != "pending" or approval.expires_at <= now():
        raise AppError(409, "approval_closed", "This request has expired or was already decided")
    key = f"pin:{ctx.tenant_id}:{approver_email}"
    ratelimit.hit(key, 5, code="locked")
    approver_id = auth.check_pin(db, ctx.tenant_id, approver_email, pin)
    if approver_id is None:
        raise AppError(403, "wrong_pin", "Email or PIN is incorrect")
    ratelimit.clear(key)
    if approver_id == approval.requester_id:
        raise AppError(403, "self_approval", "Someone else has to approve your request")
    approver = Ctx(ctx.tenant_id, approver_id, ctx.session_id, ctx.ip)
    access.require(db, approver, "approvals.approve", _scope(approval))
    access.require(db, approver, approval.permission, _scope(approval))
    approval.status = "approved" if approve else "rejected"
    approval.approver_id, approval.decided_at = approver_id, now()
    db.flush()
    _record(db, ctx, approval, approval.status, approver_id)
    return approval


def consume(db: Session, ctx: Ctx, approval_id: UUID, action: str, payload: dict) -> None:
    """Spend an approval in the same transaction as the action it allows."""
    spent = db.scalar(update(Approval).where(
        Approval.id == approval_id, Approval.status == "approved", Approval.requester_id == ctx.user_id,
        Approval.action == action, Approval.payload == payload, Approval.expires_at > now(),
    ).values(status="consumed").returning(Approval.id))
    if spent is None:
        raise AppError(409, "approval_invalid", "This approval cannot be used for this action")


def pending(db: Session, ctx: Ctx) -> list[Approval]:
    rows = db.scalars(select(Approval).where(Approval.status == "pending", Approval.expires_at > now())
                      .order_by(Approval.id.desc()))
    return [a for a in rows if a.requester_id == ctx.user_id
            or access.can(db, ctx, "approvals.approve", _scope(a))]
