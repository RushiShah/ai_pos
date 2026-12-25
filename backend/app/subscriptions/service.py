"""Plans, what a business is paying for, and what that lets it add.

A limit or a lapse only ever stops adding things. Tills keep selling: a sale that happened is always recorded.
"""
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.models import AiRequest
from app.catalog.models import Product, ProductAttachment
from app.core.context import Ctx
from app.core.db import session_scope
from app.core.errors import AppError
from app.core.model import now
from app.modules.models import ModuleActivation
from app.notify import service as notify
from app.org.models import Branch, Register
from app.subscriptions.models import Invoice, PlanOverride, Subscription
from app.users.models import User

TRIAL_DAYS, GRACE_DAYS = 14, 7
DAYS = {"monthly": 30, "annual": 365}
CURRENCY = "USD"
# placeholder prices for the operator to change under the platform console
PLANS = [
    {"key": "starter", "name": "Starter", "monthly": "19", "annual": "190",
     "limits": {"branches": 1, "users": 5, "registers": 2, "modules": 1, "storage_mb": 250, "ai_requests": 100}},
    {"key": "growth", "name": "Growth", "monthly": "59", "annual": "590",
     "limits": {"branches": 5, "users": 25, "registers": 15, "modules": 3, "storage_mb": 2000, "ai_requests": 1000}},
    {"key": "business", "name": "Business", "monthly": "149", "annual": "1490",
     "limits": {"branches": 100, "users": 500, "registers": 300, "modules": 100, "storage_mb": 20000,
                "ai_requests": 100000}},
]
NAMES = {"branches": "branches", "users": "users", "registers": "registers", "modules": "industry modules",
         "storage_mb": "MB of images", "ai_requests": "assistant questions a month"}


def today() -> date:
    return date.today()


def plans(db: Session) -> list[dict]:
    changed = {o.key: o.data for o in db.scalars(select(PlanOverride))}
    out = []
    for plan in PLANS:
        over = changed.get(plan["key"], {})
        merged = plan | over | {"limits": plan["limits"] | over.get("limits", {})}
        out.append(merged | {p: f"{Decimal(merged[p]):.2f}" for p in ("monthly", "annual")} | {"currency": CURRENCY})
    return out


def plan(db: Session, key: str) -> dict:
    return next(p for p in plans(db) if p["key"] == key)


def get(db: Session, tenant_id: UUID, lock: bool = False) -> Subscription:
    """A business without one yet starts its trial now."""
    if lock:
        db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(f"sub:{tenant_id}", 0))))
    row = db.scalar(select(Subscription))
    if row is None:
        row = Subscription(tenant_id=tenant_id, plan="business", cycle="monthly", status="trialing",
                           period_start=today(), period_end=today() + timedelta(days=TRIAL_DAYS), cancel=False,
                           payment_reference="")
        db.add(row)
        db.flush()
    return row


def status(row: Subscription) -> str:
    if today() <= row.period_end:
        return row.status
    if row.cancel or today() > row.period_end + timedelta(days=GRACE_DAYS):
        return "lapsed"
    return "grace" if row.status == "trialing" else "past_due"


def usage(db: Session) -> dict:
    count = lambda query: db.scalar(select(func.count()).select_from(query.subquery()))  # noqa: E731
    month = now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    stored = db.scalar(select(func.coalesce(func.sum(Product.image_bytes), 0)))
    stored += db.scalar(select(func.coalesce(func.sum(ProductAttachment.size), 0)))
    return {"branches": count(select(Branch.id).where(Branch.archived_at.is_(None))),
            "users": count(select(User.id).where(User.status != "inactive")),
            # the register web orders are recorded on is the system's own
            "registers": count(select(Register.id).where(Register.archived_at.is_(None), Register.code != "WEB")),
            "modules": count(select(ModuleActivation.id).where(ModuleActivation.active)),
            "storage_mb": -(-stored // 1_000_000),
            "ai_requests": count(select(AiRequest.id).where(AiRequest.created_at >= month))}


def require_current(db: Session, tenant_id: UUID) -> Subscription:
    row = get(db, tenant_id, lock=True)
    if status(row) == "lapsed":
        raise AppError(402, "subscription_lapsed", "The subscription has ended. Choose a plan to add more.")
    return row


def require_room(db: Session, tenant_id: UUID, what: str) -> None:
    row = require_current(db, tenant_id)
    allowed = plan(db, row.plan)["limits"][what]
    if usage(db)[what] >= allowed:
        raise AppError(409, "plan_limit", f"Your plan allows {allowed} {NAMES[what]}. Upgrade to add more.",
                       {"limit": allowed, "what": what})


def _charge(reference: str) -> None:
    """Simulated: a real payment provider plugs in here."""
    if "decline" in reference:
        raise AppError(402, "payment_declined", "The payment was declined")


def _invoice(db: Session, row: Subscription, amount: Decimal) -> None:
    number = f"SUB-{db.scalar(select(func.count()).select_from(Invoice)) + 1:05d}"
    db.add(Invoice(tenant_id=row.tenant_id, number=number, plan=row.plan, cycle=row.cycle, amount=amount,
                   currency=CURRENCY, status="paid", period_start=row.period_start, period_end=row.period_end))
    db.flush()


def change(db: Session, ctx: Ctx, key: str, cycle: str, reference: str) -> Subscription:
    row = get(db, ctx.tenant_id, lock=True)
    wanted = plan(db, key)
    over = [f"{v} {NAMES[k]}" for k, v in usage(db).items()
            if k != "ai_requests" and v > wanted["limits"][k]]
    if over:
        raise AppError(409, "over_plan", f"You use more than this plan allows: {', '.join(over)}")
    price = Decimal(wanted[cycle])
    credit = Decimal(0)
    if status(row) == "active":  # what is left of the period already paid for comes off
        length = max((row.period_end - row.period_start).days, 1)
        left = max((row.period_end - today()).days, 0)
        credit = (Decimal(plan(db, row.plan)[row.cycle]) * left / length).quantize(Decimal("0.01"))
    amount = max(price - credit, Decimal(0))
    _charge(reference)
    row.plan, row.cycle, row.status, row.cancel, row.payment_reference = key, cycle, "active", False, reference
    row.period_start, row.period_end = today(), today() + timedelta(days=DAYS[cycle])
    _invoice(db, row, amount)
    return row


def renew(tenant_id) -> int:
    """Charge a subscription that has run out. Called by the jobs process."""
    with session_scope(tenant_id) as db:
        row = db.scalar(select(Subscription).with_for_update())
        if row is None or row.status != "active" or row.cancel or today() < row.period_end:
            return 0
        try:
            _charge(row.payment_reference)
        except AppError:
            notify.staff(db, row.tenant_id, "tenant.administer", "billing", "Your subscription payment failed",
                         "Update the payment method to keep adding to your business.", link="/billing",
                         dedupe=f"billing:{row.period_end}")
            return 0
        row.period_start = row.period_end
        row.period_end = row.period_start + timedelta(days=DAYS[row.cycle])
        _invoice(db, row, Decimal(plan(db, row.plan)[row.cycle]))
        return 1


WARN_AT = Decimal("0.8")


def warn(tenant_id) -> None:
    """Say so before a limit stops someone adding, or a trial or plan runs out. Each thing once."""
    with session_scope(tenant_id) as db:
        row = get(db, tenant_id, lock=True)
        allowed = plan(db, row.plan)["limits"]
        month = f"{today():%Y-%m}"
        for what, used in usage(db).items():
            if allowed[what] > 0 and used >= allowed[what] * WARN_AT:
                notify.staff(db, tenant_id, "tenant.administer", "billing",
                             f"You have used {used} of {allowed[what]} {NAMES[what]}",
                             "Upgrade before this stops you adding more.", link="/billing",
                             dedupe=f"limit:{what}:{month}")
        left = (row.period_end - today()).days
        if 0 <= left <= 3 and (row.status == "trialing" or row.cancel):
            title = "Your trial ends soon" if row.status == "trialing" else "Your plan ends soon"
            notify.staff(db, tenant_id, "tenant.administer", "billing", title,
                         f"It runs until {row.period_end}. Choose a plan to carry on adding.", link="/billing",
                         dedupe=f"ending:{row.period_end}")
