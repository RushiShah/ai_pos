from dataclasses import dataclass, field

PLANS = ("trial", "standard", "enterprise")


@dataclass(frozen=True)
class ModuleManifest:
    key: str
    name: str
    description: str
    features: list[str] = field(default_factory=list)
    permissions: list[str] = field(default_factory=list)
    settings: list[str] = field(default_factory=list)
    requires: list[str] = field(default_factory=list)
    min_plan: str = "trial"
    available: bool = False


MODULES: dict[str, ModuleManifest] = {}


def add(module: ModuleManifest) -> None:
    MODULES[module.key] = module


# PRD 3.2 industry modules. Each becomes available when sub-project 6 builds it.
BUILT = {"restaurant", "salon", "gym", "repair", "pharmacy", "wholesale", "retail", "hospitality"}

for _key, _name, _description in [
    ("retail", "Retail and grocery", "Scales, variable weight, shelf labels, replenishment"),
    ("restaurant", "Restaurant and food service", "Menus, tables, kitchen display, recipes"),
    ("hospitality", "Hospitality", "Rooms, bookings, check-in and guest bills"),
    ("salon", "Salon, spa and appointments", "Calendar, resources, packages"),
    ("pharmacy", "Pharmacy and regulated retail", "Batch, expiry, recall, restricted products"),
    ("wholesale", "Wholesale and B2B", "Price lists, credit terms, sales orders"),
    ("repair", "Repair, service and warranty", "Work orders, parts, warranty"),
    ("gym", "Gym, club and memberships", "Plans, check-in, class booking"),
]:
    add(ModuleManifest(key=_key, name=_name, description=_description, available=_key in BUILT))
