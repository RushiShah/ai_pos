import time
from datetime import date, timedelta
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.platform import flags
from app.access import service as access
from app.ai import actions, analysis, drafts, tools
from app.ai.models import AiAction, AiRequest
from app.ai.provider import PROMPT_VERSION, model
from app.audit import service as audit
from app.auth.deps import CurrentCtx, Db
from app.catalog import service as catalog
from app.core.errors import AppError, not_found
from app.core.model import now
from app.org.models import Branch
from app.reports import service as reports
from app.settings_ import registry, service as settings
from app.subscriptions import service as subscriptions
from app.tenants.models import Tenant

router = APIRouter(prefix="/ai", tags=["ai"])

registry.define("ai.enabled", bool, True, ["tenant"])
registry.define("ai.monthly_requests", int, 1000, ["tenant"])
registry.define("ai.require_second_person", bool, False, ["tenant"])


class Question(BaseModel):
    question: str = Field(min_length=2, max_length=500)
    branch_id: UUID | None = None


class Feedback(BaseModel):
    helpful: bool
    comment: str = Field("", max_length=500)


class Proposal(BaseModel):
    kind: Literal["set_price", "purchase_order"]
    payload: dict


class Draft(BaseModel):
    product_id: UUID | None = None
    name: str = Field("", max_length=200)
    text: str = Field("", max_length=20000)


def _on(db) -> None:
    if not settings.get(db, "ai.enabled"):
        raise AppError(403, "ai_off", "The assistant is switched off for this business")


def _today(db) -> date:
    zone = db.scalar(select(Branch.timezone).order_by(Branch.created_at).limit(1)) or "UTC"
    return now().astimezone(ZoneInfo(zone)).date()


def _branches(db, ctx, branch_id=None):
    """The branches whose figures this user may analyse."""
    branches = reports.allowed(db, ctx, reports.REPORTS["sales"])
    if branch_id:
        branches = {branch_id} if branches is None else branches & {branch_id}
    return branches


@router.post("/ask")
def ask(data: Question, ctx: CurrentCtx, db: Db):
    _on(db)
    flags.require(db, "ai")
    paid = subscriptions.require_current(db, ctx.tenant_id)
    allowance = min(settings.get(db, "ai.monthly_requests"),
                    subscriptions.plan(db, paid.plan)["limits"]["ai_requests"])
    month = now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    used = db.scalar(select(func.count(AiRequest.id)).where(AiRequest.created_at >= month))
    if used >= allowance:
        raise AppError(429, "quota_reached", "This month's allowance of questions is used up")
    started = time.monotonic()
    llm = model()
    plan = llm.plan(data.question)
    tool = tools.TOOLS.get(plan["tool"])
    if tool:
        out = tool(db, ctx, plan["period"], data.branch_id, _today(db))
    elif plan["tool"] == "clarify":
        asked = data.question.strip().rstrip("?.")
        out = {"answer": "For which period? I can look at today, yesterday, this or last week, and this or last "
                         "month.",
               "columns": [], "rows": [], "start": None, "end": None, "source": None,
               "suggestions": [f"{asked} {p}?" for p in ("yesterday", "this week", "last month")]}
    else:
        out = {"answer": "I can answer questions about sales, margin, stock and customers, and I cannot change "
                         "anything from a question. Try one of these.",
               "columns": [], "rows": [], "start": None, "end": None, "source": None,
               "suggestions": tools.SUGGESTIONS}
    row = AiRequest(tenant_id=ctx.tenant_id, user_id=ctx.user_id, question=data.question,
                    tool=plan["tool"], provider=llm.name, prompt_version=PROMPT_VERSION,
                    tokens=plan["tokens"], latency_ms=int((time.monotonic() - started) * 1000))
    db.add(row)
    db.flush()
    return {"id": row.id, "tool": row.tool, "simulated": llm.simulated, "branch_id": data.branch_id, **out}


@router.get("/log")
def log(ctx: CurrentCtx, db: Db):
    """Your own questions; whoever manages settings sees everyone's."""
    query = select(AiRequest).order_by(AiRequest.id.desc()).limit(200)
    if access.allowed_ids(db, ctx, "settings.edit", "branch") is not None:
        query = query.where(AiRequest.user_id == ctx.user_id)
    return [{"id": r.id, "at": r.created_at, "question": r.question, "tool": r.tool, "helpful": r.helpful,
             "comment": r.comment, "tokens": r.tokens, "latency_ms": r.latency_ms} for r in db.scalars(query)]


@router.post("/log/{id}/feedback")
def feedback(id: UUID, data: Feedback, ctx: CurrentCtx, db: Db):
    row = db.get(AiRequest, id)
    if row is None or row.user_id != ctx.user_id:
        raise not_found()
    row.helpful, row.comment = data.helpful, data.comment
    return {"ok": True}


@router.get("/forecast")
def forecast(ctx: CurrentCtx, db: Db, days: int = 14, branch_id: UUID | None = None):
    _on(db)
    if not 1 <= days <= 90:
        raise AppError(422, "validation_error", "Look ahead between 1 and 90 days")
    return analysis.forecast(db, ctx, days, _branches(db, ctx, branch_id), _today(db))


@router.get("/anomalies")
def anomalies(ctx: CurrentCtx, db: Db, branch_id: UUID | None = None):
    _on(db)
    return {"flags": analysis.anomalies(db, ctx, _branches(db, ctx, branch_id), _today(db)),
            "note": "Things that differ from the usual. They are not proof that anything is wrong."}


@router.get("/insights")
def insights(ctx: CurrentCtx, db: Db, branch_id: UUID | None = None):
    _on(db)
    branches, today = _branches(db, ctx, branch_id), _today(db)
    out = {"pairs": analysis.pairs(db, ctx, branches, today), "staffing": analysis.staffing(db, ctx, branches, today),
           "promotions": analysis.offers(db, branches, today)}
    customers = access.allowed_ids(db, ctx, "customers.view", "branch")
    out["lapsed_customers"] = analysis.lapsed(db, today) if customers is None else []
    costs = access.allowed_ids(db, ctx, "costs.view", "branch")
    out["low_margins"] = analysis.low_margins(db, ctx, branches, today) if costs is None else []
    return out


def _action(row: AiAction) -> dict:
    return {"id": row.id, "kind": row.kind, "preview": row.preview, "status": row.status, "result": row.result,
            "at": row.created_at, "requested_by": row.requested_by, "decided_by": row.decided_by}


@router.get("/actions")
def proposed(ctx: CurrentCtx, db: Db):
    rows = db.scalars(select(AiAction).order_by(AiAction.id.desc()).limit(200))
    everyone = access.allowed_ids(db, ctx, "settings.edit", "branch") is None
    return [_action(r) for r in rows if everyone or r.requested_by == ctx.user_id]


@router.post("/actions", status_code=201)
def propose(data: Proposal, ctx: CurrentCtx, db: Db):
    _on(db)
    parsed, preview, _ = actions.parse(db, ctx, data.kind, data.payload)
    row = AiAction(tenant_id=ctx.tenant_id, kind=data.kind, payload=parsed.model_dump(mode="json"),
                   preview=preview(db, ctx, parsed), status="pending", requested_by=ctx.user_id)
    db.add(row)
    db.flush()
    return _action(row)


def _pending(db, id: UUID) -> AiAction:
    row = db.get(AiAction, id, with_for_update=True)
    if row is None:
        raise not_found()
    if row.status != "pending":
        raise AppError(409, "already_decided", "This has already been decided")
    return row


def _decide(db, ctx, row: AiAction, status: str, result: str = ""):
    row.status, row.result, row.decided_by, row.decided_at = status, result, ctx.user_id, now()
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action=f"ai.{status}", entity_type="ai_action",
                 entity_id=row.id, after={"kind": row.kind, "preview": row.preview}, ip=ctx.ip)
    return _action(row)


@router.post("/actions/{id}/approve")
def approve(id: UUID, ctx: CurrentCtx, db: Db):
    _on(db)
    row = _pending(db, id)
    parsed, _, execute = actions.parse(db, ctx, row.kind, row.payload)
    if settings.get(db, "ai.require_second_person") and row.requested_by == ctx.user_id:
        raise AppError(409, "second_person", "Someone else must approve what you proposed")
    return _decide(db, ctx, row, "done", execute(db, ctx, parsed))


@router.post("/actions/{id}/reject")
def reject(id: UUID, ctx: CurrentCtx, db: Db):
    row = _pending(db, id)
    actions.parse(db, ctx, row.kind, row.payload)
    return _decide(db, ctx, row, "rejected")


@router.post("/drafts/{kind}")
def draft(kind: Literal["description", "category", "campaign", "message", "summary", "invoice"], data: Draft,
          ctx: CurrentCtx, db: Db):
    _on(db)
    need = {"description": "products.edit", "category": "products.edit", "campaign": "promotions.create",
            "message": "customers.view", "summary": "reports.view", "invoice": "purchasing.create"}[kind]
    allowed = access.allowed_ids(db, ctx, need, "branch")
    if allowed is not None and not allowed:
        raise AppError(403, "forbidden", "You do not have permission to do this")
    out = {"simulated": model().simulated}
    if kind == "description":
        if data.product_id is None:
            raise AppError(422, "validation_error", "Choose a product")
        return out | {"text": drafts.description(db, catalog.get(db, data.product_id))}
    if kind == "category":
        return out | {"category": drafts.category(db, data.name)}
    if kind == "invoice":
        return out | drafts.invoice(db, data.text)
    if kind == "campaign":
        return out | {"text": drafts.campaign(db.get(Tenant, ctx.tenant_id).name, data.text or "new offers this week")}
    if kind == "message":
        return out | {"text": drafts.message(data.name or "customer", data.text or "your recent visit")}
    return out | {"text": drafts.summary(data.text)}
