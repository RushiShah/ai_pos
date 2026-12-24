from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class Ctx:
    tenant_id: UUID
    user_id: UUID
    session_id: UUID
    ip: str | None
