from typing import Annotated
from zoneinfo import available_timezones

from pydantic import AfterValidator, BaseModel, EmailStr, Field, StringConstraints

from app.auth.passwords import MIN_LENGTH
from app.core.reference import COUNTRIES, CURRENCIES


def _one_of(values, label):
    def check(v: str) -> str:
        if v not in values:
            raise ValueError(f"Unknown {label}")
        return v

    return AfterValidator(check)


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Email = Annotated[EmailStr, AfterValidator(str.lower)]
Password = Annotated[str, Field(min_length=MIN_LENGTH, max_length=200)]
Country = Annotated[str, _one_of(COUNTRIES, "country")]
Currency = Annotated[str, _one_of(CURRENCIES, "currency")]
Timezone = Annotated[str, _one_of(available_timezones(), "time zone")]
Locale = Annotated[str, StringConstraints(pattern=r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$")]


class Signup(BaseModel):
    business_name: Name
    owner_name: Name
    email: Email
    password: Password
    country: Country
    currency: Currency
    locale: Locale
    timezone: Timezone
    business_type: Name


class Login(BaseModel):
    email: Email
    password: Annotated[str, Field(max_length=200)]
    totp: Annotated[str, Field(max_length=10)] | None = None


class UserOut(BaseModel):
    id: str
    email: str
    name: str


class TenantOut(BaseModel):
    id: str
    name: str
    country: str
    currency: str
    locale: str
    timezone: str


class Me(BaseModel):
    user: UserOut
    tenant: TenantOut
    csrf_token: str


class EmailOnly(BaseModel):
    email: Email


class NewPassword(BaseModel):
    token: Annotated[str, Field(max_length=200)]
    password: Password


class EmailLink(BaseModel):
    token: str = Field(max_length=200)
    totp: str | None = Field(None, max_length=20)
