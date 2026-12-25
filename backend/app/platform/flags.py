"""Switches the operator can throw for every business at once."""
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.platform.models import Flag

FLAGS = {"ai": "Assistant", "online_orders": "Online orders", "public_api": "Public API"}


def on(db: Session, key: str) -> bool:
    row = db.get(Flag, key)
    return True if row is None else row.enabled


def require(db: Session, key: str) -> None:
    if not on(db, key):
        raise AppError(403, "feature_off", f"{FLAGS[key]} is switched off by the service operator for now")
