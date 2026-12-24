from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, model_validator

from app.auth.schemas import Name


class RoleIn(BaseModel):
    name: Name
    permissions: list[str]


class RoleOut(BaseModel):
    id: UUID
    name: str
    permissions: list[str]
    is_template: bool


class AssignmentIn(BaseModel):
    role_id: UUID
    scope_type: Literal["tenant", "legal_entity", "branch", "warehouse", "register"]
    scope_id: UUID | None = None
    expires_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def scope_matches_type(self):
        if (self.scope_type == "tenant") != (self.scope_id is None):
            raise ValueError("scope_id is required for every scope except tenant")
        return self
