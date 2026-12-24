from fastapi import APIRouter
from sqlalchemy import select

from app.core.config import settings
from app.core.db import session_scope
from app.core.errors import not_found
from app.providers.models import MockMessage

router = APIRouter(tags=["development"])


@router.get("/dev/outbox")
def outbox():
    """Messages the simulated providers "sent". Holds sign-in links, so development only."""
    if settings.app_env not in ("development", "test"):
        raise not_found()
    with session_scope() as db:
        rows = db.scalars(select(MockMessage).order_by(MockMessage.id.desc()).limit(100))
        return [{"channel": m.channel, "to": m.recipient, "subject": m.subject, "body": m.body,
                 "simulated": True} for m in rows]
