from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Query
from sqlalchemy import select

from app.access import service as access
from app.audit.models import AuditEvent
from app.auth.deps import CurrentCtx, Db
from app.org.router import serialise

router = APIRouter(tags=["audit"])


@router.get("/audit")
def audit_log(ctx: CurrentCtx, db: Db, entity_type: str | None = None, actor_id: UUID | None = None,
              since: datetime | None = Query(None, alias="from"), until: datetime | None = Query(None, alias="to"),
              cursor: UUID | None = None, limit: int = Query(50, ge=1, le=100)):
    access.require(db, ctx, "audit.view")
    filters = [
        (entity_type, lambda v: AuditEvent.entity_type == v), (actor_id, lambda v: AuditEvent.actor_id == v),
        (since, lambda v: AuditEvent.created_at >= v), (until, lambda v: AuditEvent.created_at <= v),
        (cursor, lambda v: AuditEvent.id < v),
    ]
    query = select(AuditEvent).where(*(make(v) for v, make in filters if v is not None))
    rows = db.scalars(query.order_by(AuditEvent.id.desc()).limit(limit + 1)).all()
    items = [serialise(r) for r in rows[:limit]]
    if access.allowed_ids(db, ctx, "costs.view", "branch") == set():
        for item in items:
            for side in (item["before"], item["after"]):
                if side:
                    side.pop("cost", None)
    return {"items": items,
            "next_cursor": rows[limit - 1].id if len(rows) > limit else None}
