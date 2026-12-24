from uuid import UUID

from sqlalchemy.orm import Session

from app.org.models import Branch, LegalEntity, Warehouse


def create_defaults(db: Session, tenant_id: UUID, business_name: str, timezone: str) -> None:
    entity = LegalEntity(tenant_id=tenant_id, name=business_name)
    db.add(entity)
    db.flush()
    branch = Branch(tenant_id=tenant_id, legal_entity_id=entity.id, name="Main branch", code="MAIN",
                    timezone=timezone)
    db.add(branch)
    db.flush()
    db.add(Warehouse(tenant_id=tenant_id, branch_id=branch.id, name="Main store"))
