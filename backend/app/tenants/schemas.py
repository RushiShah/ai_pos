from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints

from app.auth.schemas import Locale, Name, Timezone
from app.core import contrast


def _readable(colour: str) -> str:
    if contrast.ratio(colour, "#FFFFFF") < 4.5:
        raise ValueError("White text on this colour is hard to read. Choose a darker colour.")
    return colour


class Branding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    accent: Annotated[str, StringConstraints(pattern=r"^#[0-9A-Fa-f]{6}$"), AfterValidator(_readable)] | None = None
    theme: Annotated[str, StringConstraints(pattern=r"^(fresh|modern|orange)$")] | None = None
    logo: Annotated[str, StringConstraints(pattern=r"^data:image/(png|jpeg);base64,[A-Za-z0-9+/=]+$",
                                           max_length=300_000)] | None = None
    receipt_header: str | None = None
    receipt_footer: str | None = None


class TenantPatch(BaseModel):
    name: Name | None = None
    locale: Locale | None = None
    timezone: Timezone | None = None
    profile: dict[str, Any] | None = None
    branding: Branding | None = None
