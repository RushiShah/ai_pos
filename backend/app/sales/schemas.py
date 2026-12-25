from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field

from app.auth.schemas import Name
from app.core.types import Money, Quantity, Rate


class Component(BaseModel):
    name: Name
    rate: Rate
    compound: bool = False


class Line(BaseModel):
    product_id: UUID
    name: Name
    sku: str | None = None
    quantity: Quantity
    unit_price: Money
    discount: Money = Decimal(0)
    components: list[Component] = Field([], max_length=10)
    override: bool = False  # the cashier changed the price
    choices: list[UUID] = []  # alternatives picked inside a configurable bundle
    serials: list[Annotated[str, Field(max_length=100)]] = Field([], max_length=200)


class Options(BaseModel):
    inclusive: bool
    rounding: Literal["half_up", "half_even"]
    level: Literal["line", "total"]
    minor_units: int = Field(ge=0, le=4)
    cash_step: Money = Decimal(0)


class Totals(BaseModel):
    net: Money
    taxes: dict[str, Money]
    total: Money
    payable: Money


class CustomerRef(BaseModel):
    id: UUID | None = None
    name: str = Field("", max_length=200)
    phone: str = Field("", max_length=50)


class AppliedPromotion(BaseModel):
    """An offer the till applied; its amount is already part of the line's discount."""
    id: UUID
    line: int = Field(ge=0, lt=500)
    name: Name
    amount: Money = Field(gt=0)


class PaymentIn(BaseModel):
    id: UUID
    method: Name
    amount: Money = Field(gt=0)
    reference: str = Field("", max_length=100)
    authorisation_id: UUID | None = None  # for methods that are confirmed before the sale


class Check(BaseModel):
    """Who confirmed age or prescription for a restricted item."""
    line: int = Field(ge=0, lt=500)
    reference: str = Field("", max_length=100)
    confirmed_by: UUID


class SaleIn(BaseModel):
    id: UUID
    number: Name
    cashier_id: UUID
    sold_at: AwareDatetime
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    lines: list[Line] = Field(min_length=1, max_length=500)
    options: Options
    order_discount: Money = Decimal(0)
    approved_by: UUID | None = None
    totals: Totals
    tendered: Money  # cash handed over
    payments: list[PaymentIn] = Field([], max_length=20)  # empty: all cash
    customer: CustomerRef | None = None
    note: str = Field("", max_length=500)
    fields: dict[Name, Annotated[str, Field(max_length=200)]] = Field({}, max_length=10)
    document_id: UUID | None = None  # the quote or order this came from
    order_type: str = Field("", max_length=50)
    channel: Literal["in_store", "self_checkout", "online", "delivery", "phone", "other"] = "in_store"
    shift_id: UUID | None = None
    salesperson_id: UUID | None = None  # who earns the commission; the cashier when unnamed
    promotions: list[AppliedPromotion] = Field([], max_length=2000)
    checks: list[Check] = Field([], max_length=500)
    coupon_codes: list[Annotated[str, Field(max_length=40)]] = Field([], max_length=10)
