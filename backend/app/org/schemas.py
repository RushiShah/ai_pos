from datetime import date
from typing import Any
from uuid import UUID

from pydantic import BaseModel, model_validator

from app.auth.schemas import Name, Timezone


class Patch(BaseModel):
    """All fields optional; the ones listed in `required` may not be set to null."""

    @model_validator(mode="after")
    def no_nulls(self):
        nullable = {"trading_name", "timezone_optional"}
        for field in self.model_fields_set - nullable:
            if getattr(self, field) is None:
                raise ValueError(f"{field} cannot be empty")
        return self


class LegalEntityIn(BaseModel):
    name: Name
    trading_name: str | None = None
    contact: dict[str, Any] = {}
    tax_registrations: list[dict[str, str]] = []


class LegalEntityPatch(Patch):
    name: Name | None = None
    trading_name: str | None = None
    contact: dict[str, Any] | None = None
    tax_registrations: list[dict[str, str]] | None = None


class BranchIn(BaseModel):
    legal_entity_id: UUID
    name: Name
    code: Name
    address: dict[str, Any] = {}
    timezone: Timezone | None = None
    business_hours: dict[str, Any] = {}
    holidays: list[date] = []


class BranchPatch(Patch):
    name: Name | None = None
    code: Name | None = None
    address: dict[str, Any] | None = None
    timezone: Timezone | None = None
    business_hours: dict[str, Any] | None = None
    holidays: list[date] | None = None


class WarehouseIn(BaseModel):
    branch_id: UUID
    name: Name


class RegisterIn(BaseModel):
    branch_id: UUID
    name: Name
    code: Name


class DeviceIn(BaseModel):
    register_id: UUID
    name: Name
    device_code: Name


class NamePatch(Patch):
    name: Name | None = None


class CodedPatch(Patch):
    name: Name | None = None
    code: Name | None = None
