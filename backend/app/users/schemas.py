from uuid import UUID

from pydantic import BaseModel, Field

from app.access.schemas import AssignmentIn
from app.auth.schemas import Email, Name


class Invite(BaseModel):
    email: Email
    name: Name
    assignments: list[AssignmentIn] = Field(min_length=1)


class UserOut(BaseModel):
    id: UUID
    email: str
    name: str
    status: str
