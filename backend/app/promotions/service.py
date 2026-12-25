from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.model import now
from app.customers import service as loyalty
from app.org.models import Branch
from app.promotions.engine import apply
from app.promotions.models import Promotion, PromotionUse


def engine_view(p: Promotion, used: int = 0) -> dict:
    """A promotion as the engine (here and on the till) reads it."""
    remaining = None if p.usage_limit is None else max(p.usage_limit - used, 0)
    return {**p.rules, "id": str(p.id), "name": p.name, "code": p.code, "remaining": remaining}


def uses(db: Session) -> dict[UUID, int]:
    return dict(db.execute(select(PromotionUse.promotion_id, func.count()).group_by(PromotionUse.promotion_id)).all())


def for_till(db: Session, branch_id: UUID) -> list[dict]:
    used = uses(db)
    rows = db.scalars(select(Promotion).where(Promotion.active))
    out = [engine_view(p, used.get(p.id, 0)) for p in rows]
    return [p for p in out if (not p["branch_ids"] or str(branch_id) in p["branch_ids"])
            and (not p["ends_at"] or p["ends_at"] > now().isoformat())]


def check(db: Session, data, products: dict, branch_id: UUID, customer) -> tuple[Decimal, set[str]]:
    """(how much of the discount is offers the server agrees with, flags). Never refuses."""
    claimed: dict[tuple[int, str], Decimal] = {}
    for a in data.promotions:
        claimed[a.line, str(a.id)] = claimed.get((a.line, str(a.id)), Decimal(0)) + a.amount
    manual = [line.discount - sum((v for (i, _), v in claimed.items() if i == n), Decimal(0))
              for n, line in enumerate(data.lines)]
    rows = db.scalars(select(Promotion).where(or_(Promotion.active, Promotion.id.in_([a.id for a in data.promotions])))
                      .order_by(Promotion.id).with_for_update()).all()
    if not rows and not claimed:
        return Decimal(0), set()
    local = data.sold_at.astimezone(ZoneInfo(db.get(Branch, branch_id).timezone))
    lines = [{"product_id": str(line.product_id), "category_id": products[line.product_id].category_id and
              str(products[line.product_id].category_id), "quantity": line.quantity, "unit_price": line.unit_price,
              "discount": max(manual[n], Decimal(0)), "override": line.override} for n, line in enumerate(data.lines)]
    ctx = {"at": data.sold_at, "weekday": local.weekday(), "time": local.strftime("%H:%M"), "branch_id": str(branch_id),
           "channel": data.channel, "customer_group": customer.price_group if customer else None,
           "codes": data.coupon_codes, "minor_units": data.options.minor_units, "rounding": data.options.rounding}
    expected = {(a["line"], a["id"]): a["amount"]
                for a in apply(lines, [engine_view(p) for p in rows if p.active], ctx)}

    flags = set()
    if expected != claimed or any(m < 0 for m in manual):
        flags.add("promotion_differs")
    used = uses(db)
    taken = {id for _, id in claimed}
    family = loyalty.family(db, customer.id) if customer else []
    for p in rows:
        if str(p.id) not in taken:
            continue
        if p.usage_limit is not None and used.get(p.id, 0) >= p.usage_limit:
            flags.add("promotion_limit")
        if p.per_customer_limit is not None:
            mine = db.scalar(select(func.count()).select_from(PromotionUse).where(
                PromotionUse.promotion_id == p.id, PromotionUse.customer_id.in_(family)))
            if not customer or mine >= p.per_customer_limit:
                flags.add("promotion_limit")
    agreed = sum((min(v, expected.get(k, Decimal(0))) for k, v in claimed.items()), Decimal(0))
    return agreed, flags


def record(db: Session, sale, data) -> None:
    totals: dict[UUID, Decimal] = {}
    for a in data.promotions:
        totals[a.id] = totals.get(a.id, Decimal(0)) + a.amount
    db.flush()
    db.add_all(PromotionUse(tenant_id=sale.tenant_id, promotion_id=id, sale_id=sale.id, customer_id=sale.customer_id,
                            amount=amount) for id, amount in totals.items())
