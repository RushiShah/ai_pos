from uuid import UUID

from sqlalchemy.orm import Session

from app.org.models import Branch, LegalEntity


def create_defaults(db: Session, tenant_id: UUID, business_name: str, timezone: str) -> None:
    entity = LegalEntity(tenant_id=tenant_id, name=business_name)
    db.add(entity)
    db.flush()
    db.add(Branch(tenant_id=tenant_id, legal_entity_id=entity.id, name="Main branch", code="MAIN",
                  timezone=timezone))
