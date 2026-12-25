"""Everything a till needs to sell with no network."""
from typing import Annotated

from fastapi.encoders import jsonable_encoder
from pydantic import Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.hardware import service as hardware
from app.access import service as access
from app.auth import service as auth
from app.catalog import service as catalog
from app.catalog.models import Category, PriceEntry, PriceList, Product
from app.core.context import Ctx
from app.core.reference import minor_units
from app.customers import service as loyalty
from app.customers.models import Customer
from app.modules import billing, service as modules
from app.payments import service as payments
from app.org.models import Branch, Device, LegalEntity, Register
from app.pharmacy.router import restrictions
from app.pos.devices import Till
from app.promotions import service as promotions
from app.settings_ import registry, service as settings
from app.shifts import service as shifts
from app.tax import service as tax
from app.tenants.models import Tenant
from app.users.models import User

registry.define("pos.offline_max_hours", int, 72, ["tenant"])
registry.define("pos.offline_max_sales", int, 500, ["tenant"])
registry.define("pos.discount_limit_percent", Annotated[int, Field(ge=0, le=100)], 10, ["tenant", "branch"])

for _kind, _prefix in (("weight", "21"), ("price", "20")):
    registry.define(f"retail.{_kind}_prefix", Annotated[str, Field(pattern=r"^2\d$")], _prefix, ["tenant"])

CACHED_CUSTOMERS = 2000  # the newest; a till holds no more of this data than it needs


def staff_ctx(till: Till, user_id) -> Ctx:
    return Ctx(till.tenant_id, user_id, None, None)


def build(db: Session, till: Till) -> dict:
    tenant = db.get(Tenant, till.tenant_id)
    register = db.get(Register, till.register_id)
    branch = db.get(Branch, register.branch_id)
    scope = access.Scope("register", register.id)

    products = db.scalars(select(Product).where(Product.archived_at.is_(None)).order_by(Product.name)).all()
    products = [p for p in products if branch.id not in p.unavailable_branch_ids]
    described = catalog.describe(db, products, with_cost=False)

    lists = db.scalars(select(PriceList).where(
        or_(PriceList.branch_id.is_(None), PriceList.branch_id == branch.id))).all()
    entries = db.scalars(select(PriceEntry).where(PriceEntry.list_id.in_([p.id for p in lists]))).all()

    staff = []
    for user in db.scalars(select(User).where(User.status == "active").order_by(User.name)):
        ctx = staff_ctx(till, user.id)
        verifier = auth.till_verifier(db, user.id)
        if verifier and access.can(db, ctx, "sales.create", scope):
            staff.append({"id": user.id, "name": user.name, "verifier": verifier,
                          "can_discount": access.can(db, ctx, "sales.approve", scope),
                          "can_refund": access.can(db, ctx, "sales.refund", scope)})

    def value(key):
        return settings.get(db, key, branch_id=branch.id)

    shift = shifts.current(db, register.id)
    owed = loyalty.owed_by_customer(db)
    rest = jsonable_encoder({
        "tenant": {"name": tenant.name, "currency": tenant.currency, "locale": tenant.locale, "timezone": branch.timezone,
                   "minor_units": minor_units(tenant.currency), "branding": tenant.branding},
        "branch": {"id": branch.id, "name": branch.name, "code": branch.code, "address": branch.address},
        "register": {"id": register.id, "name": register.name, "code": register.code},
        "device": {"id": till.device_id, "number": db.get(Device, till.device_id).number},
        "categories": [{"id": c.id, "name": c.name} for c in db.scalars(select(Category).order_by(Category.name))],
        "price_lists": [{"id": p.id, "branch_id": p.branch_id, "starts_at": p.starts_at, "ends_at": p.ends_at,
                         "customer_group": p.customer_group,
                         "prices": [{"product_id": e.product_id, "price": str(e.price),
                                     "min_quantity": str(e.min_quantity)} for e in entries if e.list_id == p.id]}
                        for p in lists],
        "tax_categories": tax.listing(db),
        "tax_options": {"inclusive": value("tax.prices_include_tax"), "rounding": value("tax.rounding_mode"),
                        "level": value("tax.rounding_level"), "cash_step": value("tax.cash_rounding_step")},
        "payment_methods": payments.methods(db, branch.id),
        "shift": shift and {"id": shift.id, "opened_at": shift.opened_at,
                            "opening_float": payments.money(db, till.tenant_id, shift.opening_float)},
        "receipt_prefix": value("numbering.receipt_prefix"),
        "tax_region": value("tax.region"),
        "hardware": [{"id": str(d.id), "kind": d.kind, "name": d.name}
                     for d in hardware.devices(db, till.register_id)],
        "require_shift": value("pos.require_shift"),
        "blind_count": value("pos.blind_count"),
        "staff": staff,
        "customers": [{"id": c.id, "name": c.name, "phone": c.phone, "price_group": c.price_group,
                       "tax_exempt": c.tax_exempt, "region": c.region,
                       "reverse_charge": c.reverse_charge,
                       "owed": payments.money(db, till.tenant_id, owed.get(c.id, 0)),
                       "points": loyalty.plain(loyalty.points(db, c.id)) if value("loyalty.enabled") else "0",
                       "credit_limit": None if c.credit_limit is None else payments.money(db, till.tenant_id,
                                                                                          c.credit_limit)}
                      for c in db.scalars(select(Customer).where(Customer.archived_at.is_(None))
                                          .order_by(Customer.created_at.desc()).limit(CACHED_CUSTOMERS))],
        "promotions": promotions.for_till(db, branch.id),
        "loyalty": value("loyalty.enabled"),
        "scale": {k: value(f"retail.{k}") for k in ("weight_prefix", "price_prefix")}
                 if "retail" in modules.active_keys(db) else None,
        "restrictions": restrictions(db) if "pharmacy" in modules.active_keys(db) else [],
        "discount_limit_percent": value("pos.discount_limit_percent"),
        "sale_fields": value("pos.sale_fields"),
        "registrations": [" ".join(r.values()) for r in db.get(LegalEntity, branch.legal_entity_id).tax_registrations],
        "orders_enabled": value("sales.orders_enabled") or bool(modules.active_keys(db) & billing.BILLING_MODULES),
        "limits": {"offline_max_hours": value("pos.offline_max_hours"),
                   "offline_max_sales": value("pos.offline_max_sales")},
    })
    return rest | {"products": described}  # already plain, and by far the largest part
