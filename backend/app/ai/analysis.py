"""Arithmetic on the business's own records: forecasts, pairs, lapsed customers and unusual activity."""
import statistics
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal
from itertools import combinations
from uuid import UUID

from sqlalchemy import func, select

from app.catalog.models import Product
from app.customers.models import Customer
from app.payments.models import Refund
from app.reports import costs, facts
from app.sales.models import Cancellation, Sale
from app.shifts import service as shifts
from app.shifts.models import Shift
from app.stock.models import StockMovement
from app.users.models import User

ZERO = Decimal(0)
HISTORY = 90


def money(value) -> str:
    return f"{Decimal(value):.2f}"


def _facts(db, ctx, start: date, end: date, branches):
    return facts.load(db, ctx.tenant_id, start, end, branches)


def forecast(db, ctx, days: int, branches, today: date) -> dict:
    """Recent daily demand, projected forward. The range is one standard deviation of past weeks."""
    rows = _facts(db, ctx, today - timedelta(days=HISTORY), today - timedelta(days=1), branches)
    daily: dict = defaultdict(lambda: defaultdict(float))
    for f in rows:
        daily[f["product"]][f["day"]] += float(f["quantity"])
    first = min((f["day"] for f in rows), default=today.isoformat())
    basis = max((today - date.fromisoformat(first)).days, 1)
    out = []
    for product_id, sold in daily.items():
        series = [sold.get((today - timedelta(days=n)).isoformat(), 0.0) for n in range(basis, 0, -1)]
        recent = series[-28:]
        rate = max(sum(recent) / len(recent), 0)
        weeks = [sum(series[i:i + 7]) for i in range(len(series) % 7, len(series), 7)]
        spread = statistics.pstdev(weeks) if len(weeks) > 1 else rate * 7 * 0.5
        error = spread * (days / 7) ** 0.5
        product = db.get(Product, UUID(product_id))
        held = None
        if product.track_stock:
            held = db.scalar(select(func.coalesce(func.sum(StockMovement.quantity), 0))
                             .where(StockMovement.product_id == product.id))
        expected = rate * days
        earlier = sum(series[-56:-28])
        trend = round((sum(recent) - earlier) * 100 / earlier) if earlier > 0 and basis > 28 else None
        out.append({"product_id": product_id, "name": product.name, "expected": f"{expected:.1f}",
                    "low": f"{max(expected - error, 0):.1f}", "high": f"{expected + error:.1f}",
                    "daily": f"{rate:.2f}", "trend_percent": trend, "on_hand": None if held is None else f"{held:.0f}",
                    "days_of_stock": None if held is None or not rate else int(max(float(held), 0) / rate)})
    out.sort(key=lambda r: (r["days_of_stock"] is None, r["days_of_stock"] or 0, r["name"]))
    confidence = "low" if basis < 28 else "medium" if basis < 63 else "fair"
    return {"days": days, "basis_days": basis, "confidence": confidence, "products": out[:200],
            "note": f"An estimate from the last {basis} days of sales, not a promise. Ranges are about two chances "
                    "in three. Seasons, holidays and offers are not modelled."}


def pairs(db, ctx, branches, today: date) -> list[dict]:
    rows = _facts(db, ctx, today - timedelta(days=HISTORY * 2), today, branches)
    baskets, names, appears = defaultdict(set), {}, Counter()
    for f in rows:
        if f["kind"] == "sale":
            baskets[f["sale_id"]].add(f["product"])
            names[f["product"]] = f["name"]
    together = Counter()
    for items in baskets.values():
        appears.update(items)
        together.update(combinations(sorted(items, key=lambda i: names[i]), 2))
    return [{"first": names[a], "second": names[b], "together": n, "share": round(100 * n / appears[a])}
            for (a, b), n in together.most_common(10) if n >= 3]


def lapsed(db, today: date) -> list[dict]:
    """Customers who have stayed away twice as long as they usually do."""
    visits = defaultdict(set)
    for customer_id, sold_at in db.execute(select(Sale.customer_id, Sale.sold_at)
                                           .where(Sale.customer_id.is_not(None))):
        visits[customer_id].add(sold_at.date())
    out = []
    for customer_id, days in visits.items():
        days = sorted(days)
        if len(days) < 2:
            continue
        usual = statistics.median((b - a).days for a, b in zip(days, days[1:]))
        away = (today - days[-1]).days
        if away > max(usual * 2, 14):
            customer = db.get(Customer, customer_id)
            if customer.merged_into or customer.archived_at:
                continue
            out.append({"id": str(customer.id), "name": customer.name, "last_visit": days[-1].isoformat(),
                        "days_away": away, "usual_gap": round(usual), "visits": len(days)})
    return sorted(out, key=lambda r: -r["visits"])[:50]


def staffing(db, ctx, branches, today: date) -> list[dict]:
    """Sales per weekday and hour over four weeks, to set the rota against."""
    rows = _facts(db, ctx, today - timedelta(days=28), today - timedelta(days=1), branches)
    slots = defaultdict(set)
    for f in rows:
        if f["kind"] == "sale":
            slots[(date.fromisoformat(f["day"]).weekday(), f["hour"])].add(f["sale_id"])
    names = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
    busiest = sorted(slots.items(), key=lambda item: -len(item[1]))[:10]
    return [{"weekday": names[w], "hour": h, "sales_a_week": round(len(ids) / 4, 1)} for (w, h), ids in busiest]


def offers(db, branches, today: date) -> list[dict]:
    """What each offer of the last 90 days gave away, and whether baskets with it were bigger."""
    since = today - timedelta(days=HISTORY)
    query = select(Sale.total, Sale.payload).where(func.date(Sale.sold_at) >= since)
    if branches is not None:
        query = query.where(Sale.branch_id.in_(branches))
    used: dict = defaultdict(lambda: [0, ZERO, ZERO])  # baskets, given away, their value
    plain = []
    for total, payload in db.execute(query):
        applied = payload.get("promotions") or []
        if not applied:
            plain.append(total)
        for name in {p["name"] for p in applied}:
            g = used[name]
            g[0] += 1
            g[1] += sum(Decimal(p["amount"]) for p in applied if p["name"] == name)
            g[2] += total
    usual = sum(plain, ZERO) / len(plain) if plain else None
    out = []
    for name, (times, given, value) in sorted(used.items(), key=lambda item: -item[1][1]):
        average = value / times
        verdict = ("Too few baskets to judge" if times < 10 or usual is None
                   else "Baskets with it are bigger: keep it" if average > usual * Decimal("1.1")
                   else "Baskets with it are no bigger: consider changing it")
        out.append({"name": name, "times": times, "given": money(given), "basket": money(average),
                    "usual_basket": None if usual is None else money(usual), "suggestion": verdict})
    return out


def _sales_swing(db, ctx, branches, today: date) -> list[dict]:
    """Last week against the weeks before it."""
    rows = _facts(db, ctx, today - timedelta(days=63), today - timedelta(days=1), branches)
    week = (today - timedelta(days=7)).isoformat()
    recent = sum((f["total"] for f in rows if f["day"] >= week), ZERO)
    older = [f for f in rows if f["day"] < week]
    if not older:
        return []
    weeks = (today - timedelta(days=7) - date.fromisoformat(min(f["day"] for f in older))).days // 7
    if weeks < 4:
        return []
    usual = sum((f["total"] for f in older), ZERO) / weeks
    if not usual or abs(recent - usual) <= usual / 2:
        return []
    return [{"kind": "sales", "who": "All sales",
             "why": f"{money(recent)} in the last 7 days, against {money(usual)} in a usual week"}]


def low_margins(db, ctx, branches, today: date) -> list[dict]:
    rows = costs.add(db, _facts(db, ctx, today - timedelta(days=30), today, branches))
    totals = defaultdict(lambda: [ZERO, ZERO, ""])
    for f in rows:
        g = totals[f["product"]]
        g[0] += f["net"] - f["return_net"]
        g[1] += f["cost"]
        g[2] = f["name"]
    out = []
    for net, cost, name in totals.values():
        if net > 0 and cost > 0 and (net - cost) / net < Decimal("0.15"):
            out.append({"name": name, "margin_percent": int((net - cost) * 100 / net),
                        "suggestion": f"Raise the price by about {int((cost / Decimal('0.75') / net - 1) * 100) + 1}% "
                                      "to reach a 25% margin"})
    return out[:20]


def _outliers(per_person: dict, names: dict, kind: str, what: str, minimum: Decimal, figure) -> list[dict]:
    """Someone far above the others is worth a look. Nothing more than that."""
    out = []
    for person, value in per_person.items():
        others = [v for p, v in per_person.items() if p != person] or [ZERO]
        usual = statistics.median(others)
        if value >= minimum and value > usual * 3:
            out.append({"kind": kind, "who": names.get(person, "Unknown"),
                        "why": f"{what}: {figure(value)} in 30 days, against {figure(usual)} for others"})
    return out


def anomalies(db, ctx, branches, today: date) -> list[dict]:
    since = today - timedelta(days=30)
    names = {u.id: u.name for u in db.scalars(select(User))}

    def mine(column):
        return [] if branches is None else [column.in_(branches)]

    discounts, sales_by = defaultdict(lambda: ZERO), defaultdict(lambda: ZERO)
    for f in _facts(db, ctx, since, today, branches):
        if f["kind"] == "sale":
            discounts[UUID(f["cashier"])] += f["discounts"]
            sales_by[UUID(f["cashier"])] += f["total"]
    flags = _outliers(discounts, names, "discounts", "Discounts given", Decimal(100), money)
    flags += _sales_swing(db, ctx, branches, today)

    refunds = dict(db.execute(select(Refund.made_by, func.sum(Refund.amount))
                              .where(func.date(Refund.created_at) >= since, *mine(Refund.branch_id))
                              .group_by(Refund.made_by)).all())
    flags += _outliers({p: refunds.get(p, ZERO) for p in {*refunds, *sales_by}}, names, "refunds",
                       "Money refunded", Decimal(100), money)

    thrown = dict(db.execute(select(Cancellation.cashier_id, func.count())
                             .where(func.date(Cancellation.cancelled_at) >= since, *mine(Cancellation.branch_id))
                             .group_by(Cancellation.cashier_id)).all())
    flags += _outliers({p: Decimal(thrown.get(p, 0)) for p in {*thrown, *sales_by}}, names, "cancellations",
                       "Baskets cancelled", Decimal(5), lambda v: f"{v:.0f}")

    for shift in db.scalars(select(Shift).where(Shift.closed_at.is_not(None), func.date(Shift.closed_at) >= since,
                                                *mine(Shift.branch_id))):
        summary = shifts.summary(db, shift)
        if summary["difference"] and Decimal(summary["difference"]) != 0:
            flags.append({"kind": "cash", "who": summary["closed_by"],
                          "why": f"Drawer {summary['register']} differed by {summary['difference']} on "
                                 f"{shift.closed_at:%d %b}"})

    for product_id, actor, quantity in db.execute(
            select(StockMovement.product_id, StockMovement.actor_id, StockMovement.quantity).where(
                StockMovement.kind.in_(("adjust", "write_off", "damage")), func.date(StockMovement.created_at) >= since,
                func.abs(StockMovement.quantity) >= 20)):
        flags.append({"kind": "stock", "who": names.get(actor, "Unknown"),
                      "why": f"A large stock change of {quantity:.0f} to {db.get(Product, product_id).name}"})
    return flags
