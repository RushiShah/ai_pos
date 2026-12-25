"""The only things a question can run: read-only reports, under the asker's own permissions."""
from datetime import date, timedelta
from decimal import Decimal

from app.access import service as access
from app.ai import analysis
from app.core.errors import AppError
from app.payments.service import money
from app.reports.router import present, run
from app.settings_ import service as settings


def span(period: str, today: date, default: str) -> tuple[date, date]:
    period = period or default
    monday, first = today - timedelta(days=today.weekday()), today.replace(day=1)
    return {"today": (today, today), "yesterday": (today - timedelta(days=1),) * 2,
            "this_week": (monday, today), "last_week": (monday - timedelta(days=7), monday - timedelta(days=1)),
            "this_month": (first, today),
            "last_month": ((first - timedelta(days=1)).replace(day=1), first - timedelta(days=1)),
            "last_30": (today - timedelta(days=29), today)}[period]


def _require(db, ctx, permission: str):
    branches = access.allowed_ids(db, ctx, permission, "branch")
    if branches is not None and not branches:
        raise AppError(403, "forbidden", "You do not have permission to see this")
    return branches


def _by(db, ctx, report, start, end, branch_id, group="day") -> dict:
    return run(db, ctx, report, start, end, branch_id, group=group)


def _result(db, ctx, data: dict, rows: list, answer: str, report: str, start=None, end=None) -> dict:
    shown = present(db, ctx.tenant_id, {**data, "rows": rows}) if data else {"columns": [], "rows": rows}
    return {"answer": answer, "columns": shown["columns"], "rows": shown["rows"],
            "start": start and start.isoformat(), "end": end and end.isoformat(), "source": {"report": report}}


def sales_summary(db, ctx, period, branch_id, today):
    start, end = span(period, today, "yesterday")
    data = _by(db, ctx, "sales", start, end, branch_id)
    totals = data["totals"]
    total = money(db, ctx.tenant_id, totals.get("total", 0))
    return _result(db, ctx, data, data["rows"],
                   f"Sales from {start} to {end} were {total} including tax, from "
                   f"{int(totals.get('transactions', 0))} sales.", "sales", start, end)


def top_products(db, ctx, period, branch_id, today):
    start, end = span(period, today, "this_month")
    data = _by(db, ctx, "sales", start, end, branch_id, "product")
    rows = data["rows"][:10]
    named = ", ".join(r["group"] for r in rows[:3]) or "nothing sold"
    return _result(db, ctx, data, rows, f"Best sellers from {start} to {end}: {named}.", "sales", start, end)


def _compare(db, ctx, report, key, value, branch_id, today):
    """This report for the last 30 days against the 30 before, row by row."""
    start, end = span("last_30", today, "last_30")
    before = (start - timedelta(days=30), start - timedelta(days=1))
    now = _by(db, ctx, report, start, end, branch_id, "product")
    old = _by(db, ctx, report, *before, branch_id, "product")
    current = {r[key]: r[value] for r in now["rows"]}
    return start, end, {r[key]: (r[value], current.get(r[key], Decimal(0))) for r in old["rows"]}


def declining_products(db, ctx, period, branch_id, today):
    start, end, pairs = _compare(db, ctx, "sales", "group", "total", branch_id, today)
    rows = sorted(({"name": n, "before": a, "now": b, "change": b - a} for n, (a, b) in pairs.items() if b < a),
                  key=lambda r: r["change"])[:10]
    data = {"columns": [{"key": "name", "label": "Product", "kind": "text"},
                        {"key": "before", "label": "30 days before", "kind": "money"},
                        {"key": "now", "label": "Last 30 days", "kind": "money"},
                        {"key": "change", "label": "Change", "kind": "money"}], "totals": {}}
    named = ", ".join(r["name"] for r in rows[:3])
    answer = (f"Falling most in the last 30 days: {named}." if rows
              else "No product sold less in the last 30 days than in the 30 before.")
    return _result(db, ctx, data, rows, answer, "sales", start, end)


def margin_change(db, ctx, period, branch_id, today):
    start, end = span("last_30", today, "last_30")
    now = _by(db, ctx, "margin", start, end, branch_id)
    old = _by(db, ctx, "margin", start - timedelta(days=30), start - timedelta(days=1), branch_id)

    def percent(data):
        revenue = data["totals"].get("revenue") or Decimal(0)
        return (data["totals"].get("profit", 0) * 100 / revenue) if revenue else None

    a, b = percent(old), percent(now)
    previous = {r["name"]: r for r in old["rows"]}
    rows = []
    for r in now["rows"]:
        was = previous.get(r["name"])
        if was and was["revenue"] and r["revenue"]:
            change = r["profit"] / r["revenue"] - was["profit"] / was["revenue"]
            if change:
                rows.append((change, {**r}))
    rows = [r for _, r in sorted(rows, key=lambda item: item[0])[:10]]
    if a is None or b is None:
        answer = "There is not enough in both periods to compare margin."
    else:
        word = "fell" if b < a else "rose" if b > a else "did not change"
        answer = f"Estimated gross margin {word}: {a:.1f}% before, {b:.1f}% in the last 30 days."
        if rows:
            answer += f" The biggest drop is in {rows[0]['name']}."
    return _result(db, ctx, now, rows, answer, "margin", start, end)


def branches_vs_target(db, ctx, period, branch_id, today):
    start, end = span(period, today, "this_month")
    data = _by(db, ctx, "sales", start, end, branch_id, "branch")
    daily = Decimal(settings.get(db, "reports.daily_sales_target"))
    if not daily:
        return _result(db, ctx, data, data["rows"], "No daily sales target is set. Set one in Settings to compare.",
                       "sales", start, end)
    target = daily * ((end - start).days + 1)
    rows = [r for r in data["rows"] if r["total"] < target]
    named = ", ".join(r["group"] for r in rows) or "none"
    return _result(db, ctx, data, rows,
                   f"Below the target of {money(db, ctx.tenant_id, target)} from {start} to {end}: {named}.",
                   "sales", start, end)


def business_summary(db, ctx, period, branch_id, today):
    start, end = span(period, today, "last_30")
    before = (start - (end - start) - timedelta(days=1), start - timedelta(days=1))
    data = _by(db, ctx, "sales", start, end, branch_id, "product")
    total, was = (d["totals"].get("total", Decimal(0))
                  for d in (data, _by(db, ctx, "sales", *before, branch_id, "product")))
    answer = f"Sales from {start} to {end} were {money(db, ctx.tenant_id, total)}"
    if was:
        change = (total - was) * 100 / was
        answer += f", {'up' if change >= 0 else 'down'} {abs(change):.0f}% on the {(end - start).days + 1} days before"
    answer += "."
    if data["rows"]:
        answer += f" The best seller was {data['rows'][0]['group']}."
    return _result(db, ctx, data, data["rows"][:5], answer, "sales", start, end)


def reorder(db, ctx, period, branch_id, today):
    data = _by(db, ctx, "low_stock", today, today, branch_id)
    named = ", ".join(r["name"] for r in data["rows"][:5])
    answer = (f"{len(data['rows'])} items are at or below their reorder point, including {named}." if data["rows"]
              else "Nothing with a reorder point has fallen to it.")
    return _result(db, ctx, data, data["rows"], answer, "low_stock", today, today)


def lapsed_customers(db, ctx, period, branch_id, today):
    access.require(db, ctx, "customers.view")
    rows = analysis.lapsed(db, today)
    named = ", ".join(r["name"] for r in rows[:3])
    answer = (f"{len(rows)} regular customers are overdue a visit, including {named}." if rows
              else "No regular customer is overdue a visit.")
    out = _result(db, ctx, {}, rows, answer, "customers", end=today)
    out["columns"] = [{"key": "name", "label": "Customer", "kind": "text"},
                      {"key": "last_visit", "label": "Last visit", "kind": "date"},
                      {"key": "days_away", "label": "Days away", "kind": "number"}]
    return out


TOOLS = {f.__name__: f for f in (sales_summary, top_products, declining_products, margin_change, branches_vs_target,
                                 reorder, lapsed_customers, business_summary)}
SUGGESTIONS = ["What were sales yesterday?", "Which products have declining sales?", "Why did gross margin decrease?",
               "Which branches are below target?", "What stock should we reorder?",
               "Which customers have not returned recently?"]
