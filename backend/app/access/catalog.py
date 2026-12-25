"""Every permission is "<resource>.<action>". Role templates follow the PRD personas."""

ACTIONS = ("view", "create", "edit", "approve", "void", "refund", "export", "administer")

_resources: dict[str, tuple[str, ...]] = {}


def register(resource: str, actions: tuple[str, ...]) -> None:
    unknown = set(actions) - set(ACTIONS)
    if unknown:
        raise ValueError(f"unknown actions {unknown}")
    _resources[resource] = tuple(actions)


def all_permissions() -> set[str]:
    return {f"{r}.{a}" for r, actions in _resources.items() for a in actions}


CRUD = ("view", "create", "edit")
for _name, _actions in {
    "tenant": ("view", "edit", "export", "administer"),
    "legal_entities": CRUD, "branches": CRUD, "warehouses": CRUD, "registers": CRUD, "devices": CRUD,
    "users": (*CRUD, "administer"),
    "roles": CRUD,
    "approvals": ("view", "approve"),
    "settings": ("view", "edit"),
    "modules": ("view", "administer"),
    "audit": ("view", "export"),
    "security": ("view", "administer"),
    # enforced by later sub-projects
    "products": (*CRUD, "export"),
    "sales": (*CRUD, "approve", "void", "refund", "export"),
    "payments": ("view", "create", "refund"),
    "shifts": (*CRUD, "approve"),
    "inventory": (*CRUD, "approve", "export"),
    "suppliers": CRUD,
    "purchasing": (*CRUD, "approve", "export"),
    "customers": (*CRUD, "export"),
    "promotions": CRUD,
    "employees": CRUD,
    "expenses": (*CRUD, "approve", "export"),
    "reports": ("view", "export"),
    "kitchen": ("view", "edit"),
    "taxes": ("view", "edit"),
    "costs": ("view",),  # purchase cost and margin
}.items():
    register(_name, _actions)


def _grant(spec: str) -> set[str]:
    """"sales:view,create products:*" -> permission names that exist."""
    out = set()
    for part in spec.split():
        resource, actions = part.split(":")
        allowed = _resources[resource]
        out |= {f"{resource}.{a}" for a in (allowed if actions == "*" else actions.split(",")) if a in allowed}
    return out


_SITE = "branches:view warehouses:view registers:view devices:view"
_TEMPLATES = {
    "Branch Manager": f"{_SITE} registers:create,edit devices:create,edit users:view,create,edit,administer roles:view "
                      "approvals:* settings:view taxes:view costs:view products:* sales:* payments:* shifts:* inventory:* "
                      "suppliers:view purchasing:view,create,approve customers:* promotions:* employees:* expenses:* reports:*",
    "Store Manager": f"{_SITE} approvals:* products:view,create,edit sales:* payments:* shifts:* inventory:* "
                     "customers:* promotions:* reports:view taxes:view",
    "Cashier": "taxes:view registers:view products:view sales:view,create payments:view,create shifts:view,create "
               "customers:view,create,edit",
    "Sales Associate": "taxes:view products:view sales:view,create customers:view,create,edit inventory:view",
    "Inventory Manager": "costs:view taxes:view warehouses:view products:* inventory:* suppliers:* purchasing:view,create reports:*",
    "Warehouse Operator": "warehouses:view products:view inventory:view,create,edit",
    "Purchasing Manager": "costs:view products:view suppliers:* purchasing:* inventory:view reports:*",
    "Accountant": "costs:view taxes:* sales:view,export payments:view expenses:* reports:* audit:view",
    "HR Manager": "users:view employees:* reports:view",
    "Waiter": "products:view sales:view,create,edit payments:view,create kitchen:view",
    "Kitchen Staff": "kitchen:* products:view",
}
TEMPLATE_NAMES = ("Owner", "Head Office Admin", *_TEMPLATES, "Auditor")


def template_permissions(name: str) -> set[str]:
    everything = all_permissions()
    if name == "Owner":
        return everything
    if name == "Head Office Admin":
        return everything - {"tenant.administer"}
    if name == "Auditor":
        return {p for p in everything if p.endswith((".view", ".export"))} - {"tenant.export"}
    return _grant(_TEMPLATES[name])
