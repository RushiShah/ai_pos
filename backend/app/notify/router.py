from typing import Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update

from app.access import service as access
from app.auth.deps import CurrentCtx, Db
from app.core.errors import not_found
from app.core.model import now
from app.notify import service
from app.notify.models import Message, Notification, Preference, Template
from app.settings_ import service as settings

router = APIRouter(tags=["notifications"])


class Choice(BaseModel):
    app: bool = True
    email: bool = False
    push: bool = False


class TemplateIn(BaseModel):
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=1000)


@router.get("/notifications")
def mine(ctx: CurrentCtx, db: Db):
    rows = db.scalars(select(Notification).where(Notification.user_id == ctx.user_id)
                      .order_by(Notification.created_at.desc(), Notification.id.desc()).limit(200))
    return [{"id": n.id, "kind": n.kind, "title": n.title, "body": n.body, "link": n.link, "at": n.created_at,
             "read": n.read_at is not None} for n in rows]


@router.get("/notifications/unread")
def unread(ctx: CurrentCtx, db: Db):
    return {"count": db.scalar(select(func.count()).select_from(Notification).where(
        Notification.user_id == ctx.user_id, Notification.read_at.is_(None)))}


@router.post("/notifications/read-all")
def read_all(ctx: CurrentCtx, db: Db):
    db.execute(update(Notification).where(Notification.user_id == ctx.user_id, Notification.read_at.is_(None))
               .values(read_at=now()))
    return {"ok": True}


@router.post("/notifications/{id}/read")
def read(id: UUID, ctx: CurrentCtx, db: Db):
    row = db.get(Notification, id)
    if row is None or row.user_id != ctx.user_id:
        raise not_found()
    row.read_at = row.read_at or now()
    return {"ok": True}


@router.get("/notifications/preferences")
def preferences(ctx: CurrentCtx, db: Db):
    row = db.scalar(select(Preference).where(Preference.user_id == ctx.user_id))
    chosen = row.choices if row else {}
    return [{"kind": k, "label": label, **chosen.get(k, {"app": True, "email": False, "push": False})}
            for k, label in service.KINDS.items()]


@router.put("/notifications/preferences")
def save_preferences(data: dict[str, Choice], ctx: CurrentCtx, db: Db):
    row = db.scalar(select(Preference).where(Preference.user_id == ctx.user_id))
    if row is None:
        row = Preference(tenant_id=ctx.tenant_id, user_id=ctx.user_id, choices={})
        db.add(row)
    row.choices = {**row.choices, **{k: v.model_dump() for k, v in data.items() if k in service.KINDS}}
    return {"ok": True}


Language = Literal["en", "es", "fr", "hi", "ar"]


@router.get("/message-templates")
def templates(ctx: CurrentCtx, db: Db, language: Language | None = None):
    access.require(db, ctx, "settings.view")
    language = language or settings.get(db, "messages.language")
    own = {t.key: t for t in db.scalars(select(Template).where(Template.language == language))}
    out = []
    for key in service.DEFAULTS:
        subject, body = service.default_words(key, language)
        row = own.get(key)
        out.append({"key": key, "language": language, "subject": row.subject if row else subject,
                    "body": row.body if row else body, "changed": row is not None,
                    "fields": sorted(service.fields(key))})
    return out


@router.put("/message-templates/{key}")
def save_template(key: str, data: TemplateIn, ctx: CurrentCtx, db: Db, language: Language | None = None):
    access.require(db, ctx, "settings.edit")
    if key not in service.DEFAULTS:
        raise not_found()
    service.check_template(key, data.subject, data.body)
    language = language or settings.get(db, "messages.language")
    row = db.scalar(select(Template).where(Template.key == key, Template.language == language))
    if row is None:
        row = Template(tenant_id=ctx.tenant_id, key=key, language=language)
        db.add(row)
    row.subject, row.body = data.subject, data.body
    return {"ok": True}


@router.get("/messages")
def messages(ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "settings.view")
    return [{"id": m.id, "channel": m.channel, "to": m.recipient, "subject": m.subject, "body": m.body,
             "status": m.status, "attempts": m.attempts, "error": m.error, "at": m.created_at}
            for m in db.scalars(select(Message).order_by(Message.created_at.desc()).limit(300))]
