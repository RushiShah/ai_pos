"""What a customer is owed and owes: points, tier, balance, and the records merged into them."""
from datetime import timedelta
from decimal import ROUND_DOWN, Decimal, InvalidOperation
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.model import now
from app.core.reference import minor_units
from app.customers.models import Customer, PointEntry
from app.payments import service as payments
from app.returns.models import Return
from app.sales.models import Sale
from app.settings_ import registry, service as settings
from app.tenants.models import Tenant

ZERO = Decimal(0)


def _number(value, low=ZERO) -> Decimal:
    try:
        number = Decimal(str(value))
        fine = number.is_finite() and number >= low
    except InvalidOperation:
        fine = False
    if not fine:
        raise AppError(422, "validation_error", "Enter a number that is not below zero")
    return number


def _check_tiers(db, ctx, value: list) -> None:
    names = set()
    for tier in value:
        if set(tier) != {"name", "min_spend", "multiplier"} or not tier["name"].strip() or tier["name"] in names:
            raise AppError(422, "validation_error", "Each tier needs its own name, a minimum spend and a multiplier")
        names.add(tier["name"])
        _number(tier["min_spend"])
        _number(tier["multiplier"])


registry.define("loyalty.enabled", bool, False, ["tenant"])
registry.define("loyalty.earn_rate", str, "1", ["tenant"], check=lambda db, ctx, v: _number(v))
registry.define("loyalty.point_value", str, "0.01", ["tenant"], check=lambda db, ctx, v: _number(v))
registry.define("loyalty.referral_points", int, 0, ["tenant"], check=lambda db, ctx, v: _number(v))
registry.define("loyalty.tiers", list[dict[str, str]], [], ["tenant"], check=_check_tiers)


def plain(value: Decimal) -> str:
    return f"{Decimal(value).normalize():f}"


def resolve(db: Session, id: UUID) -> Customer | None:
    """The record to use for this id: itself, or the one it was merged into."""
    row = db.get(Customer, id)
    while row is not None and row.merged_into:
        row = db.get(Customer, row.merged_into)
    return row


def family(db: Session, id: UUID) -> list[UUID]:
    """This customer and every duplicate merged into them; history is read across all."""
    ids = [id]
    for found in ids:  # grows while it is walked
        ids.extend(db.scalars(select(Customer.id).where(Customer.merged_into == found)))
    return ids


def owed_by_customer(db: Session) -> dict[UUID, Decimal]:
    """Balances still unpaid, per surviving customer."""
    sales = db.scalars(select(Sale).where(Sale.customer_id.is_not(None), payments.unpaid())).all()
    covered = payments.covered_by_sale(db, [s.id for s in sales])
    out: dict[UUID, Decimal] = {}
    for sale in sales:
        id = resolve(db, sale.customer_id).id
        out[id] = out.get(id, ZERO) + max(sale.total - covered[sale.id], ZERO)
    return out


def owed(db: Session, id: UUID) -> Decimal:
    sales = db.scalars(select(Sale).where(Sale.customer_id.in_(family(db, id)), payments.unpaid())).all()
    covered = payments.covered_by_sale(db, [s.id for s in sales])
    return sum((max(s.total - covered[s.id], ZERO) for s in sales), ZERO)


def over_limit(db: Session, customer: Customer, more: Decimal) -> bool:
    if more <= 0 or customer.credit_limit is None:
        return False
    return owed(db, customer.id) + more > customer.credit_limit


def spent(db: Session, id: UUID, since=None, but=None) -> Decimal:
    ids = family(db, id)
    sold = select(func.coalesce(func.sum(Sale.total), 0)).where(Sale.customer_id.in_(ids))
    back = (select(func.coalesce(func.sum(Return.total), 0)).join(Sale, Sale.id == Return.sale_id)
            .where(Sale.customer_id.in_(ids)))
    if but:
        sold = sold.where(Sale.id != but)
    if since:
        sold, back = sold.where(Sale.sold_at >= since), back.where(Sale.sold_at >= since)
    return db.scalar(sold) - db.scalar(back)


def tier(db: Session, id: UUID, but=None) -> dict | None:
    """The highest tier reached by spend over the last year."""
    year = spent(db, id, now() - timedelta(days=365), but)
    reached = [t for t in settings.get(db, "loyalty.tiers") if year >= Decimal(t["min_spend"])]
    return max(reached, key=lambda t: Decimal(t["min_spend"])) if reached else None


def points(db: Session, id: UUID) -> Decimal:
    return db.scalar(select(func.coalesce(func.sum(PointEntry.points), 0))
                     .where(PointEntry.customer_id.in_(family(db, id))))


def add_points(db: Session, tenant_id, customer_id, amount: Decimal, reason: str, source_id, sale_id=None) -> None:
    if amount:
        db.add(PointEntry(tenant_id=tenant_id, customer_id=customer_id, points=amount, reason=reason,
                          source_id=source_id, sale_id=sale_id))
        db.flush()


def earn(db: Session, sale: Sale, customer: Customer) -> None:
    """Points for a sale just recorded."""
    if not settings.get(db, "loyalty.enabled"):
        return
    first = not db.scalar(select(Sale.id).where(Sale.customer_id.in_(family(db, customer.id)),
                                                Sale.id != sale.id).limit(1))
    reached = tier(db, customer.id, but=sale.id)  # the tier held when the customer walked in
    rate = Decimal(settings.get(db, "loyalty.earn_rate")) * Decimal(reached["multiplier"] if reached else 1)
    add_points(db, sale.tenant_id, customer.id, (sale.total * rate).quantize(Decimal(1), ROUND_DOWN), "earned",
               sale.id, sale.id)
    bonus = Decimal(settings.get(db, "loyalty.referral_points"))
    referrer = first and customer.referred_by and resolve(db, customer.referred_by)
    if referrer:
        for who in (customer.id, referrer.id):
            add_points(db, sale.tenant_id, who, bonus, "referral", sale.id, sale.id)


def take_back(db: Session, sale: Sale, return_id: UUID) -> None:
    """Points earned on goods that came back, counted over all returns so parts add up to the whole."""
    if sale.customer_id is None or not sale.total:
        return

    def total(reason):
        return db.scalar(select(func.coalesce(func.sum(PointEntry.points), 0))
                         .where(PointEntry.sale_id == sale.id, PointEntry.reason == reason))

    returned = db.scalar(select(func.coalesce(func.sum(Return.total), 0)).where(Return.sale_id == sale.id))
    due = (total("earned") * returned / sale.total).quantize(Decimal(1), ROUND_DOWN) + total("return")
    add_points(db, sale.tenant_id, resolve(db, sale.customer_id).id, -due, "return", return_id, sale.id)


def redeem(db: Session, tenant_id, customer_id: UUID, id: UUID, amount: Decimal) -> None:
    """Turn points into store credit. The id makes a resend harmless."""
    payments.lock(db, customer_id)
    if db.scalar(select(PointEntry.id).where(PointEntry.source_id == id, PointEntry.reason == "redeemed")):
        return
    if not settings.get(db, "loyalty.enabled"):
        raise AppError(422, "validation_error", "Loyalty points are switched off")
    if amount > points(db, customer_id):
        raise AppError(422, "not_enough_points", "There are not that many points")
    places = Decimal(1).scaleb(-minor_units(db.get(Tenant, tenant_id).currency))
    value = (amount * Decimal(settings.get(db, "loyalty.point_value"))).quantize(places, ROUND_DOWN)
    add_points(db, tenant_id, customer_id, -amount, "redeemed", id)
    payments.add_value(db, tenant_id, customer_id, value, id)
