from datetime import date

from fastapi import APIRouter
from sqlalchemy import select

from app.access import service as access
from app.audit import service as audit
from app.auth.deps import CurrentCtx, Db
from app.core.errors import AppError, not_found
from app.localization.packs import PACKS, WARNING
from app.settings_ import registry, service as settings
from app.tax import service as tax
from app.tax.models import TaxCategory
from app.tenants.models import Tenant

router = APIRouter(tags=["localization"])

registry.define("tax.number_label", str, "Tax ID", ["tenant"])
registry.define("invoice.title", str, "Invoice", ["tenant"])
registry.define("invoice.footer", str, "", ["tenant"])


@router.get("/country-packs")
def packs(ctx: CurrentCtx, db: Db):
    if access.allowed_ids(db, ctx, "taxes.view", "branch") == set():
        raise AppError(403, "forbidden", "You do not have permission to do this")
    country = db.get(Tenant, ctx.tenant_id).country
    return [{"code": code, "country": name, "number_label": label, "invoice_title": title,
             "prices_include_tax": inclusive, "categories": [c for c, _ in categories], "suggested": code == country,
             "warning": WARNING}
            for code, (name, label, title, inclusive, categories) in PACKS.items()]


@router.post("/country-packs/{code}/apply")
def apply(code: str, ctx: CurrentCtx, db: Db):
    access.require(db, ctx, "taxes.edit")
    if code not in PACKS:
        raise not_found()
    _, label, title, inclusive, categories = PACKS[code]
    have = set(db.scalars(select(TaxCategory.name)))
    added = 0
    for name, components in categories:
        if name not in have:  # applying twice must not disturb rates the business has since changed
            tax.create(db, ctx, name, date.today(), components)
            added += 1
    for key, value in (("tax.number_label", label), ("invoice.title", title), ("tax.prices_include_tax", inclusive)):
        settings.put(db, ctx, key, value, "tenant", None)
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action="country_pack.apply", entity_type="tenant",
                 entity_id=ctx.tenant_id, after={"pack": code}, ip=ctx.ip)
    return {"added": added}
