"""The hierarchy tenant > legal entity > branch > warehouse/register."""
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.org.models import Branch, LegalEntity, Register, Warehouse

MODELS = {"legal_entity": LegalEntity, "branch": Branch, "warehouse": Warehouse, "register": Register}


def chain(db: Session, type: str, id: UUID) -> list[tuple[str, UUID]]:
    """The scope itself and every level above it; empty if it does not exist."""
    row = db.get(MODELS[type], id)
    if row is None:
        return []
    if type in ("warehouse", "register"):
        return [(type, id), *chain(db, "branch", row.branch_id)]
    if type == "branch":
        return [(type, id), ("legal_entity", row.legal_entity_id)]
    return [(type, id)]


def expand(db: Session, grants: set[tuple[str, UUID]], want: str) -> set[UUID]:
    """Ids of level `want` covered by the granted scopes."""
    def ids(type):
        return {i for t, i in grants if t == type}

    if want == "legal_entity":
        return ids("legal_entity")
    branches = ids("branch") | set(db.scalars(
        select(Branch.id).where(Branch.legal_entity_id.in_(ids("legal_entity")))))
    if want == "branch":
        return branches
    model = MODELS[want]
    return ids(want) | set(db.scalars(select(model.id).where(model.branch_id.in_(branches))))
