"""Hours from clock events, commission from sales."""
from datetime import date, datetime, time, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.model import now
from app.core.reference import minor_units
from app.org.models import Branch
from app.returns.models import Return
from app.sales.models import Sale
from app.staff.models import (AttendanceCorrection, AttendanceEvent, CommissionEntry, CommissionRule, Tip)
from app.tax.engine import calculate
from app.tenants.models import Tenant

ZERO = Decimal(0)


def window(start: date, end: date) -> tuple[datetime, datetime]:
    """A generous UTC window holding every local day from start to end."""
    return (datetime.combine(start, time(), timezone.utc) - timedelta(days=1),
            datetime.combine(end, time(), timezone.utc) + timedelta(days=2))


def _zones(db: Session) -> dict:
    return {b.id: ZoneInfo(b.timezone) for b in db.scalars(select(Branch))}


def _sessions(events: list) -> list[dict]:
    """One person's events, oldest first, paired into visits to work."""
    out, open_, resting = [], None, None

    def close(at):
        nonlocal open_, resting
        if resting:
            open_["rest"] += (at - resting) if at else timedelta()
            open_["problems"].append("break_not_ended")
            resting = None
        open_["out"] = at
        if at is None:
            open_["problems"].append("not_clocked_out")
        out.append(open_)
        open_ = None

    for e in events:
        if e.kind == "in":
            if open_:
                close(None)
            open_ = {"in": e.at, "branch_id": e.branch_id, "rest": timedelta(), "problems": []}
        elif open_ is None:
            out.append({"in": e.at, "out": e.at, "branch_id": e.branch_id, "rest": timedelta(),
                        "problems": ["not_clocked_in"]})
        elif e.kind == "break_start":
            resting = resting or e.at
        elif e.kind == "break_end" and resting:
            open_["rest"] += e.at - resting
            resting = None
        elif e.kind == "out":
            close(e.at)
    if open_:
        close(None)
    return out


def timesheet(db: Session, start: date, end: date, user_id: UUID | None = None,
              branch_ids: set | None = None) -> list[dict]:
    """One row per person, branch and local day. A correction replaces that day's clocked time."""
    low, high = window(start, end)
    query = select(AttendanceEvent).where(AttendanceEvent.at >= low, AttendanceEvent.at < high)
    if user_id:
        query = query.where(AttendanceEvent.user_id == user_id)
    events: dict[UUID, list] = {}
    for e in db.scalars(query.order_by(AttendanceEvent.at, AttendanceEvent.id)):
        events.setdefault(e.user_id, []).append(e)
    zones = _zones(db)
    days: dict[tuple, dict] = {}

    def row(user, branch, day):
        return days.setdefault((day, user, branch), {
            "user_id": user, "branch_id": branch, "day": day, "in": None, "out": None, "clocked_minutes": 0,
            "break_minutes": 0, "problems": [], "corrected": None})

    for user, own in events.items():
        for s in _sessions(own):
            zone = zones[s["branch_id"]]
            day = s["in"].astimezone(zone).date()
            r = row(user, s["branch_id"], day)
            r["in"] = r["in"] or s["in"].astimezone(zone).strftime("%H:%M")
            r["out"] = s["out"] and s["out"].astimezone(zone).strftime("%H:%M")
            r["problems"] += s["problems"]
            if s["out"]:
                rest = s["rest"].total_seconds()
                r["break_minutes"] += round(rest / 60)
                r["clocked_minutes"] += max(round(((s["out"] - s["in"]).total_seconds() - rest) / 60), 0)
    for r in days.values():
        r["worked_minutes"] = r["clocked_minutes"]
    fixes = select(AttendanceCorrection).where(AttendanceCorrection.day >= start, AttendanceCorrection.day <= end)
    if user_id:
        fixes = fixes.where(AttendanceCorrection.user_id == user_id)
    for c in db.scalars(fixes.order_by(AttendanceCorrection.created_at)):
        r = row(c.user_id, c.branch_id, c.day)
        r["worked_minutes"], r["corrected"] = c.worked_minutes, c.reason
    return [r for key, r in sorted(days.items(), key=lambda kv: (kv[0][0], str(kv[0][1])))
            if start <= r["day"] <= end and (branch_ids is None or r["branch_id"] in branch_ids)]


def _rule(rules: list, user_id: UUID, product) -> CommissionRule | None:
    """The most specific rule: product beats category beats everything; a person's own rule beats a general one."""
    best, chosen = -1, None
    for rule in rules:
        if rule.user_id and rule.user_id != user_id:
            continue
        if rule.product_id:
            level = 2 if rule.product_id == product.id else None
        elif rule.category_id:
            level = 1 if rule.category_id == product.category_id else None
        else:
            level = 0
        if level is None:
            continue
        score = level * 2 + bool(rule.user_id)
        if score > best:
            best, chosen = score, rule
    return chosen


def _above_target(rule: CommissionRule, before: Decimal, amount: Decimal) -> Decimal:
    """The part of this sale, as a fraction, that falls above the rule's target for the month."""
    if rule.monthly_target is None or not amount:
        return Decimal(1)
    return min(max((before + amount - rule.monthly_target) / amount, ZERO), Decimal(1))


def _sold_this_month(db: Session, user_id: UUID, at: datetime) -> Decimal:
    first = at.astimezone(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return db.scalar(select(func.coalesce(func.sum(CommissionEntry.base), 0)).where(
        CommissionEntry.user_id == user_id, CommissionEntry.reason == "sale", CommissionEntry.at >= first,
        CommissionEntry.at <= at))


def earn(db: Session, sale: Sale, data, products: dict, seller_id: UUID) -> None:
    """Credit a sale to its seller, with commission on the value before tax, after discounts."""
    rules = db.scalars(select(CommissionRule).where(CommissionRule.active).order_by(CommissionRule.id)).all()
    amount = ZERO
    if rules:
        o = data.options
        try:
            lines = calculate([line.model_dump() for line in data.lines], inclusive=o.inclusive, rounding=o.rounding,
                              level=o.level, minor_units=o.minor_units, order_discount=data.order_discount).lines
        except ValueError:
            lines = []  # the sale is already flagged; its figures cannot be trusted for commission
        before = _sold_this_month(db, seller_id, sale.sold_at)
        total = ZERO
        for l, d in zip(lines, data.lines):
            if rule := _rule(rules, seller_id, products[d.product_id]):
                total += l.net * rule.percent / 100 * _above_target(rule, before, sale.total)
        unit = Decimal(1).scaleb(-minor_units(db.get(Tenant, sale.tenant_id).currency))
        amount = total.quantize(unit, ROUND_HALF_UP)
    db.add(CommissionEntry(tenant_id=sale.tenant_id, user_id=seller_id, sale_id=sale.id, amount=amount,
                           base=sale.total, reason="sale", source_id=sale.id, at=sale.sold_at))


def take_back(db: Session, sale: Sale, return_id: UUID) -> None:
    earned = db.scalar(select(CommissionEntry).where(CommissionEntry.sale_id == sale.id,
                                                     CommissionEntry.reason == "sale"))
    if earned is None or not sale.total:
        return
    returned = db.scalar(select(func.coalesce(func.sum(Return.total), 0)).where(Return.sale_id == sale.id))
    taken = db.execute(select(func.coalesce(func.sum(CommissionEntry.amount), 0),
                              func.coalesce(func.sum(CommissionEntry.base), 0))
                       .where(CommissionEntry.sale_id == sale.id, CommissionEntry.reason == "return")).one()
    unit = Decimal(1).scaleb(-minor_units(db.get(Tenant, sale.tenant_id).currency))
    due = (earned.amount * returned / sale.total).quantize(unit, ROUND_HALF_UP) + taken[0]
    base = returned + taken[1]
    db.add(CommissionEntry(tenant_id=sale.tenant_id, user_id=earned.user_id, sale_id=sale.id, amount=-due,
                           base=-base, reason="return", source_id=return_id, at=now()))


def performance(db: Session, start: date, end: date, branch_ids: set | None = None) -> list[dict]:
    """Per person over local days: sales, value, commission, tips and hours."""
    zones = _zones(db)
    low, high = window(start, end)
    rows: dict[UUID, dict] = {}

    def row(user):
        return rows.setdefault(user, {"user_id": user, "sales": 0, "total": ZERO, "commission": ZERO, "tips": ZERO,
                                      "minutes": 0, "break_minutes": 0})

    def inside(at, branch):
        return start <= at.astimezone(zones[branch]).date() <= end and (branch_ids is None or branch in branch_ids)

    entries = db.execute(select(CommissionEntry, Sale.branch_id).join(Sale, Sale.id == CommissionEntry.sale_id)
                         .where(CommissionEntry.at >= low, CommissionEntry.at < high))
    for entry, branch in entries:
        if inside(entry.at, branch):
            r = row(entry.user_id)
            r["sales"] += entry.reason == "sale"
            r["total"] += entry.base
            r["commission"] += entry.amount
    for tip in db.scalars(select(Tip).where(Tip.at >= low, Tip.at < high)):
        if inside(tip.at, tip.branch_id):
            row(tip.user_id)["tips"] += tip.amount
    for day in timesheet(db, start, end, branch_ids=branch_ids):
        r = row(day["user_id"])
        r["minutes"] += day["worked_minutes"]
        r["break_minutes"] += day["break_minutes"]
    return list(rows.values())
