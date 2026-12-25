from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import or_, select

from app.access import service as access
from app.audit import service as audit
from app.auth.deps import CurrentCtx, Db
from app.auth.schemas import Name
from app.core.errors import AppError, not_found
from app.core.sheets import csv_response, xlsx_response
from app.payments.service import money
from app.reports import service
from app.reports.models import ReportSchedule, ReportView
from app.settings_ import registry, service as settings
from app.users.models import User

router = APIRouter(tags=["reports"])


def _check_target(db, ctx, value: str) -> None:
    try:
        fine = Decimal(value) >= 0
    except ArithmeticError:
        fine = False
    if not fine:
        raise AppError(422, "validation_error", "Enter a number that is not below zero")


registry.define("reports.daily_sales_target", str, "0", ["tenant"], check=_check_target)


class ViewIn(BaseModel):
    report: str
    name: Name
    params: dict[str, str] = Field({}, max_length=20)
    shared: bool = False


class ScheduleIn(BaseModel):
    report: str
    name: Name
    params: dict[str, str] = Field({}, max_length=20)
    frequency: Literal["daily", "weekly", "monthly"]
    email: str = Field(min_length=3, max_length=200, pattern=r"^[^@\s]+@[^@\s]+$")


def _report(key: str) -> service.Report:
    if key not in service.REPORTS:
        raise not_found()
    return service.REPORTS[key]


def _period(start: date, end: date) -> None:
    if not 0 <= (end - start).days <= 732:
        raise AppError(422, "validation_error", "Choose a period of up to two years")


def show(db, tenant_id, kind: str, value):
    """A figure as text."""
    if value is None or value == "":
        return ""
    if kind == "money":
        return money(db, tenant_id, value)
    if kind == "number":
        return f"{Decimal(value).normalize():f}"
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return str(value)


def present(db, tenant_id, data: dict) -> dict:
    kinds = {c["key"]: c["kind"] for c in data["columns"]}
    text = lambda row: {k: show(db, tenant_id, kinds[k], v) if k in kinds else v for k, v in row.items()}  # noqa: E731
    return {"columns": data["columns"], "rows": [text(r) for r in data["rows"]], "totals": text(data["totals"])}


def run(db, ctx, key: str, start: date, end: date, branch_id: UUID | None = None, permission="reports.view",
        **params) -> dict:
    report = _report(key)
    _period(start, end)
    branches = service.allowed(db, ctx, report, permission)
    if branch_id:
        branches = {branch_id} if branches is None else branches & {branch_id}
    return report.run(service.Query(db, ctx, start, end, branches, **params))


@router.get("/reports")
def catalogue(ctx: CurrentCtx, db: Db):
    if access.allowed_ids(db, ctx, "reports.view", "branch") == set():
        raise AppError(403, "forbidden", "You do not have permission to do this")
    out = []
    for key, report in service.REPORTS.items():
        try:
            service.allowed(db, ctx, report)
        except AppError:
            continue
        out.append({"key": key, "title": report.title, "description": report.description, "grouped": report.grouped,
                    "groups": list(service.GROUPS) if report.grouped else []})
    return out


@router.get("/reports/{key}")
def one(key: str, start: date, end: date, ctx: CurrentCtx, db: Db, group: str = "day", then: str = "",
        dim: str = "", value: str = "", branch_id: UUID | None = None, compare: bool = False,
        format: Literal["json", "csv", "xlsx"] = "json"):
    params = {"group": group, "then": then, "dim": dim, "value": value}
    permission = "reports.view" if format == "json" else "reports.export"
    data = run(db, ctx, key, start, end, branch_id, permission, **params)
    shown = present(db, ctx.tenant_id, data)
    if format != "json":
        header = [c["label"] for c in data["columns"]]
        rows = [[r.get(c["key"]) for c in data["columns"]] for r in shown["rows"]]
        audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action="report.export", entity_type="tenant",
                     entity_id=ctx.tenant_id, after={"report": key, "start": str(start), "end": str(end)}, ip=ctx.ip)
        name = f"{key}-{start}-{end}.{format}"
        if format == "csv":
            return csv_response(name, header, rows)
        return xlsx_response(name, header, rows,
                             {i for i, c in enumerate(data["columns"]) if c["kind"] in ("money", "number")})
    if compare:
        before = run(db, ctx, key, *service.previous(start, end), branch_id, permission, **params)
        shown["previous"] = present(db, ctx.tenant_id, before)["totals"]
        for column in data["columns"]:
            key_ = column["key"]
            if key_ in data["totals"]:
                shown["previous"].setdefault(key_, show(db, ctx.tenant_id, column["kind"], Decimal(0)))
    return shown


def _figures(db, ctx, start: date, end: date, branches, sees: set, loaded: dict) -> dict:
    q = service.Query(db, ctx, start, end, branches, loaded=loaded)
    rows = q.facts(with_costs="profit" in sees)
    add = lambda key: sum((f[key] for f in rows), Decimal(0))  # noqa: E731
    count = len({f["sale_id"] for f in rows if f["kind"] == "sale"})
    out = {"net_sales": add("net") - add("return_net"), "transactions": Decimal(count), "returns": add("returns"),
           "average_sale": add("total") / count if count else Decimal(0),
           "discounts": add("discounts"), "tax": add("tax")}
    if "profit" in sees:
        out["gross_profit"] = out["net_sales"] - add("cost")
    if "expenses" in sees:
        spent = service.expense_summary(q)["totals"]
        out["expenses"] = spent["amount"] - spent["tax"]
    return out


KPIS = {
    "net_sales": ("Net sales", "money", "sales", "Sales before tax, after discounts, less returns before tax."),
    "transactions": ("Sales made", "number", "transactions", "Number of completed sales."),
    "average_sale": ("Average sale", "money", "transactions", "Sales total including tax, divided by sales made."),
    "returns": ("Returns", "money", "returns", "Value given back for returned goods, including tax."),
    "discounts": ("Discounts", "money", "discounts", "Offers and manual discounts together."),
    "tax": ("Tax", "money", "tax", "Tax on sales less tax on returns."),
    "gross_profit": ("Gross profit (estimate)", "money", "margin",
                     "Net sales less the recorded cost of the goods that left stock."),
    "expenses": ("Expenses", "money", "expenses", "Recorded expenses before tax."),
}


@router.get("/dashboard")
def dashboard(start: date, end: date, ctx: CurrentCtx, db: Db, branch_id: UUID | None = None):
    _period(start, end)
    branches = service.allowed(db, ctx, service.REPORTS["sales"])
    if branch_id:
        branches = {branch_id} if branches is None else branches & {branch_id}
    sees = set()
    for tag, key in (("profit", "margin"), ("expenses", "expenses")):
        try:
            service.allowed(db, ctx, service.REPORTS[key])
            sees.add(tag)
        except AppError:
            pass
    loaded: dict = {}
    now_, before = (_figures(db, ctx, *span, branches, sees, loaded)
                    for span in ((start, end), service.previous(start, end)))
    days = (end - start).days + 1
    target = Decimal(settings.get(db, "reports.daily_sales_target")) * days
    kpis = [{"key": k, "label": label, "report": report, "definition": definition,
             "value": show(db, ctx.tenant_id, kind, now_[k]), "previous": show(db, ctx.tenant_id, kind, before[k]),
             "target": show(db, ctx.tenant_id, kind, target) if k == "net_sales" and target else None}
            for k, (label, kind, report, definition) in KPIS.items() if k in now_]
    q = service.Query(db, ctx, start, end, branches, loaded=loaded)
    by_day = service.sales(q)["rows"]
    q.group = "product"
    top = service.sales(q)["rows"][:5]
    return {"kpis": kpis,
            "by_day": [{"day": r["group"], "total": show(db, ctx.tenant_id, "money", r["total"])} for r in by_day],
            "top": [{"name": r["group"], "total": show(db, ctx.tenant_id, "money", r["total"])} for r in top]}


@router.get("/report-views")
def views(ctx: CurrentCtx, db: Db):
    rows = db.scalars(select(ReportView).where(or_(ReportView.user_id == ctx.user_id, ReportView.shared))
                      .order_by(ReportView.name))
    return [{"id": v.id, "report": v.report, "name": v.name, "params": v.params, "shared": v.shared,
             "mine": v.user_id == ctx.user_id} for v in rows]


@router.post("/report-views", status_code=201)
def save_view(data: ViewIn, ctx: CurrentCtx, db: Db):
    service.allowed(db, ctx, _report(data.report))
    row = ReportView(tenant_id=ctx.tenant_id, user_id=ctx.user_id, **data.model_dump())
    db.add(row)
    db.flush()
    return {"id": row.id, "params": row.params}


@router.delete("/report-views/{id}")
def delete_view(id: UUID, ctx: CurrentCtx, db: Db):
    row = db.get(ReportView, id)
    if row is None or row.user_id != ctx.user_id:
        raise not_found()
    db.delete(row)
    return {"ok": True}


@router.get("/report-schedules")
def schedules(ctx: CurrentCtx, db: Db):
    rows = db.scalars(select(ReportSchedule).where(ReportSchedule.user_id == ctx.user_id).order_by(ReportSchedule.name))
    return [{"id": s.id, "report": s.report, "name": s.name, "frequency": s.frequency, "email": s.email,
             "next_on": s.next_on} for s in rows]


@router.post("/report-schedules", status_code=201)
def schedule(data: ScheduleIn, ctx: CurrentCtx, db: Db):
    service.allowed(db, ctx, _report(data.report), "reports.export")
    # figures leave the system, so only to someone who works here
    if not db.scalar(select(User.id).where(User.email == data.email.lower(), User.status == "active")):
        raise AppError(422, "validation_error", "Send reports to the email of an active user of this business")
    row = ReportSchedule(tenant_id=ctx.tenant_id, user_id=ctx.user_id, next_on=date.today() + timedelta(days=1),
                         **data.model_dump())
    db.add(row)
    db.flush()
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action="report.schedule", entity_type="tenant",
                 entity_id=ctx.tenant_id, after={"report": data.report, "to": data.email}, ip=ctx.ip)
    return {"id": row.id}


@router.delete("/report-schedules/{id}")
def unschedule(id: UUID, ctx: CurrentCtx, db: Db):
    row = db.get(ReportSchedule, id)
    if row is None or row.user_id != ctx.user_id:
        raise not_found()
    db.delete(row)
    return {"ok": True}
