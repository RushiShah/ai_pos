from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints, model_validator

from app.auth.schemas import Name
from app.core.types import Money, Quantity

Code = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
BUNDLES = ("bundle", "kit")
STOCKED = ("physical", "composite")


class Component(BaseModel):
    product_id: UUID
    quantity: Quantity
    group: Name | None = None  # components sharing a group are alternatives


class ProductIn(BaseModel):
    name: Name
    description: str = Field("", max_length=5000)
    type: Literal["physical", "service", "digital", "bundle", "kit", "composite"] = "physical"
    sku: Code | None = None
    internal_ref: Code | None = None
    quick_key: bool = False
    returnable: bool = True
    tracking: Literal["none", "batch", "serial"] = "none"
    barcodes: list[Code] = Field([], max_length=20)
    category_id: UUID | None = None
    brand_id: UUID | None = None
    unit_id: UUID | None = None
    tax_category_id: UUID | None = None
    parent_id: UUID | None = None
    tags: list[Name] = Field([], max_length=30)
    attributes: dict[str, str] = {}
    price: Money = Decimal(0)
    cost: Money | None = None
    min_price: Money | None = None
    max_price: Money | None = None
    track_stock: bool | None = None
    unavailable_branch_ids: list[UUID] = []
    components: list[Component] = Field([], max_length=50)

    @model_validator(mode="after")
    def consistent(self):
        if len(set(self.barcodes)) != len(self.barcodes):
            raise ValueError("The same barcode is listed twice")
        if self.min_price is not None and self.price < self.min_price:
            raise ValueError("The price is below the minimum price")
        if self.max_price is not None and self.price > self.max_price:
            raise ValueError("The price is above the maximum price")
        if self.components and self.type not in BUNDLES:
            raise ValueError("Only bundles and kits have components")
        if self.track_stock is None:
            self.track_stock = self.type in STOCKED
        if self.tracking != "none" and not self.track_stock:
            raise ValueError("Batches and serial numbers need stock to be tracked")
        return self


class Named(BaseModel):
    name: Name


class CategoryIn(Named):
    parent_id: UUID | None = None


class UnitIn(Named):
    code: Code
    base_unit_id: UUID | None = None
    factor: Quantity | None = None

    @model_validator(mode="after")
    def factor_with_base(self):
        if (self.base_unit_id is None) != (self.factor is None):
            raise ValueError("A converted unit needs both a base unit and a factor")
        return self


class Image(BaseModel):
    data_url: str = Field(max_length=2_800_000)
