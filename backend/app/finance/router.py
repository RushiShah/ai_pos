import base64
import binascii
from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.access import service as access
from app.audit import service as audit
from app.auth.deps import CurrentCtx, Db
from app.auth.schemas import Name
from app.core.errors import AppError, not_found
from app.core.sheets import csv_response
from app.core.types import Money
from app.finance import service
from app.finance.models import (AccountTransfer, Expense, ExpenseCategory, MoneyAccount, PeriodClose, Settlement)
from app.org.models import Branch
from app.payments.service import lock, money
from app.providers import storage

router = APIRouter(tags=["finance"])

MAX_FILE = 5 * 1024 * 1024


class CategoryIn(BaseModel):
    name: Name
    account: str = Field("6100 Expenses", min_length=1, max_length=60)


class Attachment(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    data_url: str = Field(max_length=7_100_000)


class ExpenseIn(BaseModel):
    id: UUID
    branch_id: UUID
    category_id: UUID
    amount: Money = Field(gt=0)
    tax_amount: Money = Decimal(0)
    supplier: str = Field("", max_length=200)
    note: str = Field("", max_length=500)
    spent_on: date
    account_id: UUID | None = None
    attachment: Attachment | None = None

    @model_validator(mode="after")
    def tax_within(self):
        if self.tax_amount > self.amount:
            raise ValueError("The tax cannot be more than the amount")
        return self


class Reverse(BaseModel):
    reason: str = Field(min_length=1, max_length=300)


class AccountIn(BaseModel):
    name: Name
    kind: Literal["cash", "bank"]
    opening_balance: Money = Decimal(0)


class TransferIn(BaseModel):
    id: UUID
    from_id: UUID | None = None
    to_id: UUID | None = None
    amount: Money = Field(gt=0)
    on: date
    note: str = Field("", max_length=300)


class SettlementIn(BaseModel):
    id: UUID
    method: str = Field(min_length=1, max_length=50)
    account_id: UUID
    received: Money
    on: date
    start: date
    end: date


class CloseIn(BaseModel):
    through: date


def _may(db: Session, ctx, permission: str) -> None:
    """For books that belong to the whole business."""
    access.require(db, ctx, permission)


def _exists(db: Session, model, id: UUID):
    row = db.get(model, id)
    if row is None:
        raise not_found()
    return row


def _branches(db: Session, ctx, permission: str) -> set | None:
    allowed = access.allowed_ids(db, ctx, permission, "branch")
    if allowed is not None and not allowed:
        raise AppError(403, "forbidden", "You do not have permission to do this")
    return allowed


def _audit(db, ctx, action: str, entity: str, id, after: dict) -> None:
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action=action, entity_type=entity, entity_id=id,
                 after=after, ip=ctx.ip)


@router.get("/expense-categories")
def categories(ctx: CurrentCtx, db: Db):
    _branches(db, ctx, "expenses.view")
    return [{"id": c.id, "name": c.name, "account": c.account}
            for c in db.scalars(select(ExpenseCategory).order_by(ExpenseCategory.name))]


@router.post("/expense-categories", status_code=201)
def add_category(data: CategoryIn, ctx: CurrentCtx, db: Db):
    _branches(db, ctx, "expenses.create")
    if db.scalar(select(ExpenseCategory.id).where(ExpenseCategory.name == data.name)):
        raise AppError(409, "name_taken", "That category already exists")
    row = ExpenseCategory(tenant_id=ctx.tenant_id, **data.model_dump())
    db.add(row)
    db.flush()
    return {"id": row.id, "name": row.name, "account": row.account}


def _expense(db, ctx, e: Expense, names: dict, reversed_: set) -> dict:
    return {"id": e.id, "spent_on": e.spent_on, "category": names.get(e.category_id), "branch_id": e.branch_id,
            "amount": money(db, ctx.tenant_id, e.amount), "tax_amount": money(db, ctx.tenant_id, e.tax_amount),
            "supplier": e.supplier, "note": e.note, "account_id": e.account_id, "attachment": e.attachment_name,
            "reverses": e.reverses, "reversed": e.id in reversed_}


@router.get("/expenses")
def expenses(start: date, end: date, ctx: CurrentCtx, db: Db):
    allowed = _branches(db, ctx, "expenses.view")
    query = select(Expense).where(Expense.spent_on >= start, Expense.spent_on <= end)
    if allowed is not None:
        query = query.where(Expense.branch_id.in_(allowed))
    rows = db.scalars(query.order_by(Expense.spent_on.desc(), Expense.id.desc()).limit(1000)).all()
    names = dict(db.execute(select(ExpenseCategory.id, ExpenseCategory.name)).all())
    reversed_ = set(db.scalars(select(Expense.reverses).where(Expense.reverses.in_([r.id for r in rows]))))
    return [_expense(db, ctx, e, names, reversed_) for e in rows]


@router.post("/expenses", status_code=201)
def add_expense(data: ExpenseIn, ctx: CurrentCtx, db: Db):
    _exists(db, Branch, data.branch_id)
    access.require(db, ctx, "expenses.create", access.Scope("branch", data.branch_id))
    lock(db, data.id)
    if db.scalar(select(Expense.id).where(Expense.id == data.id)):
        return {"id": data.id}
    service.check_open(db, data.spent_on)
    _exists(db, ExpenseCategory, data.category_id)
    if data.account_id:
        _exists(db, MoneyAccount, data.account_id)
    values = data.model_dump(exclude={"attachment"})
    if data.attachment:
        try:
            head, encoded = data.attachment.data_url.split(",", 1)
            content = base64.b64decode(encoded, validate=True)
        except (ValueError, binascii.Error):
            raise AppError(422, "validation_error", "That file could not be read") from None
        if len(content) > MAX_FILE:
            raise AppError(422, "validation_error", "Attach a file of 5 MB or less")
        storage.put(f"{ctx.tenant_id}/expenses/{data.id}", content)
        values |= {"attachment_name": data.attachment.name,
                   "attachment_type": head.removeprefix("data:").split(";")[0] or "application/octet-stream"}
    db.add(Expense(tenant_id=ctx.tenant_id, made_by=ctx.user_id, **values))
    db.flush()
    _audit(db, ctx, "expense.create", "expense", data.id, {"amount": str(data.amount), "on": str(data.spent_on)})
    return {"id": data.id}


@router.post("/expenses/{id}/reverse")
def reverse(id: UUID, data: Reverse, ctx: CurrentCtx, db: Db):
    row = _exists(db, Expense, id)
    access.require(db, ctx, "expenses.approve", access.Scope("branch", row.branch_id))
    lock(db, id)
    if row.reverses or db.scalar(select(Expense.id).where(Expense.reverses == id)):
        raise AppError(409, "already_reversed", "That entry has already been reversed")
    through = service.closed_through(db)
    on = row.spent_on
    if through and on <= through:  # a closed period is corrected in the open one
        on = max(date.today(), through)
        service.check_open(db, on)
    db.add(Expense(tenant_id=ctx.tenant_id, branch_id=row.branch_id, category_id=row.category_id,
                   amount=-row.amount, tax_amount=-row.tax_amount, supplier=row.supplier, note=data.reason,
                   spent_on=on, account_id=row.account_id, reverses=row.id, made_by=ctx.user_id))
    _audit(db, ctx, "expense.reverse", "expense", id, {"reason": data.reason})
    return {"ok": True}


@router.get("/expenses/{id}/attachment")
def attachment(id: UUID, ctx: CurrentCtx, db: Db):
    row = _exists(db, Expense, id)
    access.require(db, ctx, "expenses.view", access.Scope("branch", row.branch_id))
    content = row.attachment_name and storage.get(f"{ctx.tenant_id}/expenses/{row.id}")
    if not content:
        raise not_found()
    safe = "".join(c for c in row.attachment_name if c.isascii() and (c.isalnum() or c in "._- ")) or "file"
    return Response(content, media_type=row.attachment_type, headers={
        "Content-Disposition": f'attachment; filename="{safe}"', "X-Content-Type-Options": "nosniff"})


@router.get("/money-accounts")
def accounts(ctx: CurrentCtx, db: Db):
    _may(db, ctx, "expenses.view")
    return [{"id": a.id, "name": a.name, "kind": a.kind, "balance": money(db, ctx.tenant_id, service.balance(db, a))}
            for a in db.scalars(select(MoneyAccount).order_by(MoneyAccount.name))]


@router.post("/money-accounts", status_code=201)
def add_account(data: AccountIn, ctx: CurrentCtx, db: Db):
    _may(db, ctx, "expenses.approve")
    row = MoneyAccount(tenant_id=ctx.tenant_id, **data.model_dump())
    db.add(row)
    db.flush()
    _audit(db, ctx, "account.create", "money_account", row.id, {"name": row.name})
    return {"id": row.id, "name": row.name}


@router.post("/transfers-of-money", status_code=201)
def move_money(data: TransferIn, ctx: CurrentCtx, db: Db):
    _may(db, ctx, "expenses.approve")
    service.check_open(db, data.on)
    if data.from_id == data.to_id:
        raise AppError(422, "validation_error", "Choose two different accounts")
    for end in (data.from_id, data.to_id):
        if end:
            _exists(db, MoneyAccount, end)
    lock(db, data.id)
    if not db.scalar(select(AccountTransfer.id).where(AccountTransfer.id == data.id)):
        db.add(AccountTransfer(id=data.id, tenant_id=ctx.tenant_id, from_id=data.from_id, to_id=data.to_id,
                               amount=data.amount, moved_on=data.on, note=data.note, made_by=ctx.user_id))
        _audit(db, ctx, "account.transfer", "money_account", data.from_id or data.to_id, {"amount": str(data.amount)})
    return {"ok": True}


def _settlement(db, ctx, s: Settlement) -> dict:
    cash = lambda v: money(db, ctx.tenant_id, v)  # noqa: E731
    return {"id": s.id, "method": s.method, "start": s.starts, "end": s.ends, "on": s.settled_on,
            "expected": cash(s.expected), "received": cash(s.received), "difference": cash(s.received - s.expected)}


@router.get("/settlements")
def settlements(ctx: CurrentCtx, db: Db):
    _may(db, ctx, "expenses.view")
    return [_settlement(db, ctx, s)
            for s in db.scalars(select(Settlement).order_by(Settlement.created_at.desc()).limit(500))]


@router.post("/settlements", status_code=201)
def settle(data: SettlementIn, ctx: CurrentCtx, db: Db):
    _may(db, ctx, "expenses.approve")
    service.check_open(db, data.on)
    _exists(db, MoneyAccount, data.account_id)
    lock(db, data.id)
    row = db.scalar(select(Settlement).where(Settlement.id == data.id))
    if row is None:
        row = Settlement(id=data.id, tenant_id=ctx.tenant_id, method=data.method, starts=data.start, ends=data.end,
                         expected=service.taken(db, ctx.tenant_id, data.method, data.start, data.end),
                         received=data.received, account_id=data.account_id, settled_on=data.on, made_by=ctx.user_id)
        db.add(row)
        db.flush()
        _audit(db, ctx, "settlement.create", "settlement", row.id, {"received": str(data.received)})
    return _settlement(db, ctx, row)


@router.get("/periods")
def periods(ctx: CurrentCtx, db: Db):
    _may(db, ctx, "expenses.view")
    return {"closed_through": service.closed_through(db)}


@router.post("/periods/close")
def close(data: CloseIn, ctx: CurrentCtx, db: Db):
    """Also reopens, when given an earlier date; both are kept and audited."""
    _may(db, ctx, "expenses.approve")
    previous = service.closed_through(db)
    if previous and data.through < previous:
        _may(db, ctx, "tenant.administer")
    db.add(PeriodClose(tenant_id=ctx.tenant_id, through=data.through, closed_by=ctx.user_id))
    _audit(db, ctx, "period.close", "tenant", ctx.tenant_id, {"through": str(data.through), "was": str(previous)})
    return {"closed_through": data.through}


@router.get("/journal.csv")
def journal(start: date, end: date, ctx: CurrentCtx, db: Db):
    _may(db, ctx, "expenses.export")
    if not 0 <= (end - start).days <= 366:
        raise AppError(422, "validation_error", "Choose a period of up to a year")
    return csv_response(f"journal-{start}-{end}.csv", ["date", "entry", "description", "account", "debit", "credit"],
                        service.journal(db, ctx.tenant_id, start, end))
