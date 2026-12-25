from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.access import service as access
from app.audit import service as audit
from app.auth.deps import CurrentCtx, Db
from app.subscriptions import service
from app.subscriptions.models import Invoice

router = APIRouter(tags=["subscription"])


class Reference(BaseModel):
    payment_reference: str = Field(min_length=2, max_length=100)


class Change(Reference):
    plan: Literal["starter", "growth", "business"]
    cycle: Literal["monthly", "annual"]


def _show(db, row) -> dict:
    current = service.plan(db, row.plan)
    return {"plan": row.plan, "plan_name": current["name"], "cycle": row.cycle, "status": service.status(row),
            "period_end": row.period_end, "cancel_at_period_end": row.cancel, "price": current[row.cycle],
            "currency": current["currency"], "limits": current["limits"], "usage": service.usage(db),
            "simulated_payments": True}


def _record(db, ctx, action: str, row, **after):
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action=action, entity_type="subscription",
                 entity_id=row.id, after=after or None, ip=ctx.ip)


@router.get("/subscription")
def current(ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "tenant.view")
    return _show(db, service.get(db, ctx.tenant_id, lock=True))


@router.get("/plans")
def plans(ctx: CurrentCtx, db: Db):
    return service.plans(db)


@router.get("/subscription/invoices")
def invoices(ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "tenant.administer")
    return [{"id": i.id, "number": i.number, "plan": i.plan, "cycle": i.cycle, "amount": f"{i.amount:.2f}",
             "currency": i.currency, "status": i.status, "period_start": i.period_start, "period_end": i.period_end}
            for i in db.scalars(select(Invoice).order_by(Invoice.number.desc()))]


@router.post("/subscription/change")
def change(data: Change, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "tenant.administer")
    row = service.change(db, ctx, data.plan, data.cycle, data.payment_reference)
    _record(db, ctx, "subscription.change", row, plan=data.plan, cycle=data.cycle)
    return _show(db, row)


@router.post("/subscription/payment-method")
def payment_method(data: Reference, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "tenant.administer")
    row = service.get(db, ctx.tenant_id, lock=True)
    row.payment_reference = data.payment_reference
    _record(db, ctx, "subscription.payment_method", row)
    return {"ok": True}


@router.post("/subscription/cancel")
def cancel(ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "tenant.administer")
    row = service.get(db, ctx.tenant_id, lock=True)
    row.cancel = True
    _record(db, ctx, "subscription.cancel", row)
    return _show(db, row)
