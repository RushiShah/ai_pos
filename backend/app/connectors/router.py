"""Setting up the outside services a business connects to, and working with them."""
from datetime import date
from typing import Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.access import service as access
from app.auth.deps import CurrentCtx, Db
from app.auth.schemas import Name
from app.connectors import service
from app.connectors.models import Connection, ConnectionRun
from app.core.context import Ctx
from app.core.errors import AppError, not_found
from app.modules import common
from app.orders.models import Channel

router = APIRouter(prefix="/connections", tags=["connections"])

Kind = Literal["delivery", "store", "courier", "accounting", "payroll"]
Accounts = dict[str, str]


class ConnectionIn(BaseModel):
    kind: Kind
    name: Name
    accounts: Accounts = Field(default_factory=dict, max_length=100)


class Change(BaseModel):
    behaves: Literal["ok", "down"] | None = None
    accounts: Accounts | None = Field(None, max_length=100)


class Request(BaseModel):
    order_id: UUID | None = None
    start: date | None = None
    end: date | None = None


def _show(row: Connection) -> dict:
    return {"id": row.id, "kind": row.kind, "name": row.name, "behaves": row.behaves, "last_error": row.last_error,
            "accounts": row.config.get("accounts", {})}


def _run(row: ConnectionRun) -> dict:
    return {"id": row.id, "action": row.action, "status": row.status, "summary": row.summary, "error": row.error,
            "retried": row.retried, "detail": row.detail, "created_at": row.created_at}


def _get(db: Session, model, id: UUID):
    row = db.get(model, id)
    if row is None:
        raise not_found()
    return row


def _may(db: Session, ctx: Ctx, connection: Connection, action: str) -> set | None:
    """Check the permission the action itself needs; returns the branches it is limited to."""
    if action in ("book", "track"):
        permission = "sales.create"
    elif connection.kind == "payroll":
        permission = "employees.edit"
    elif connection.kind == "accounting":
        access.require(db, ctx, "expenses.export")  # the books belong to the whole business
        return None
    else:
        access.require(db, ctx, "settings.edit")
        return None
    allowed = access.allowed_ids(db, ctx, permission, "branch")
    if allowed is not None and not allowed:
        raise AppError(403, "forbidden", "You do not have permission to do this")
    return allowed


def _do(db: Session, ctx: Ctx, connection: Connection, action: str, params: dict) -> ConnectionRun:
    allowed = _may(db, ctx, connection, action)
    needed = {"book": ("order_id",), "track": ("order_id",), "send": ("start", "end")}.get(action, ())
    if any(key not in params for key in needed):
        raise common.invalid("Give " + " and ".join(needed))
    if action == "send" and not 0 <= (date.fromisoformat(params["end"])
                                      - date.fromisoformat(params["start"])).days <= 366:
        raise common.invalid("Choose a period of up to a year")
    row = service.run(db, connection, action, params, ctx.user_id, allowed)
    common.record(db, ctx, f"connection.{action}", "connection", connection.id, status=row.status)
    return row


@router.get("")
def connections(ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "settings.edit")
    return [_show(c) for c in db.scalars(select(Connection).order_by(Connection.name, Connection.id))]


@router.post("", status_code=201)
def connect(data: ConnectionIn, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "settings.edit")
    channel_id = None
    if data.kind in service.ORDER_KINDS:
        common.lock(db, f"connections:{ctx.tenant_id}")
        channel = db.scalar(select(Channel).where(Channel.name == data.name))
        if channel is None:
            channel = Channel(tenant_id=ctx.tenant_id, name=data.name, kind=service.ORDER_KINDS[data.kind][0])
            db.add(channel)
            db.flush()
        channel_id = channel.id
    row = Connection(tenant_id=ctx.tenant_id, kind=data.kind, name=data.name, channel_id=channel_id,
                     config={"accounts": data.accounts}, behaves="ok", last_error="")
    db.add(row)
    db.flush()
    common.record(db, ctx, "connection.create", "connection", row.id, kind=data.kind, name=data.name)
    return _show(row)


@router.post("/{id}")
def change(id: UUID, data: Change, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "settings.edit")
    row = _get(db, Connection, id)
    row.behaves = data.behaves or row.behaves
    if data.accounts is not None:
        row.config = row.config | {"accounts": data.accounts}
    db.flush()
    common.record(db, ctx, "connection.change", "connection", id, behaves=row.behaves)
    return _show(row)


@router.get("/{id}/runs")
def runs(id: UUID, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "settings.edit")
    connection = _get(db, Connection, id)
    if connection.kind == "payroll":  # payslips are in there
        _may(db, ctx, connection, "send")
    return [_run(r) for r in db.scalars(select(ConnectionRun).where(ConnectionRun.connection_id == id)
                                        .order_by(ConnectionRun.created_at.desc(), ConnectionRun.id.desc()).limit(100))]


@router.post("/runs/{id}/retry")
def retry(id: UUID, ctx: CurrentCtx, db: Db):
    old = _get(db, ConnectionRun, id)
    if old.status != "failed" or old.retried:
        raise common.conflict("This has already been dealt with")
    new = _do(db, ctx, _get(db, Connection, old.connection_id), old.action, old.params)
    old.retried = True
    return _run(new)


@router.post("/{id}/{action}")
def act(id: UUID, action: Literal["receive", "publish", "book", "track", "send"], data: Request, ctx: CurrentCtx,
        db: Db):
    return _run(_do(db, ctx, _get(db, Connection, id), action, data.model_dump(mode="json", exclude_none=True)))
