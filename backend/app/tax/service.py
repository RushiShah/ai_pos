from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.access import service as access
from app.audit import service as audit
from app.core.context import Ctx
from app.core.errors import AppError, not_found
from app.settings_ import registry
from app.tax.models import TaxCategory, TaxRateSet


def _cash_step(db, ctx, value: str) -> None:
    try:
        step = Decimal(value)
    except InvalidOperation:
        step = Decimal(-1)
    if not (step.is_finite() and 0 <= step <= 100):
        raise AppError(422, "validation_error", "Enter a step such as 0.05, or 0 for none")


registry.define("tax.prices_include_tax", bool, False, ["tenant"])
registry.define("tax.rounding_mode", Literal["half_up", "half_even"], "half_up", ["tenant"])
registry.define("tax.rounding_level", Literal["line", "total"], "line", ["tenant"])
registry.define("tax.cash_rounding_step", str, "0", ["tenant"], check=_cash_step)


def components_for(db: Session, category_id: UUID, on: date) -> list:
    """The tax components in force on a date; empty if none have started."""
    row = db.scalar(select(TaxRateSet).where(TaxRateSet.category_id == category_id, TaxRateSet.effective_from <= on)
                    .order_by(TaxRateSet.effective_from.desc()).limit(1))
    return row.components if row else []


def require_category(db: Session, category_id: UUID) -> TaxCategory:
    row = db.get(TaxCategory, category_id)
    if row is None:
        raise not_found()
    return row


def add_rates(db: Session, ctx: Ctx, category_id: UUID, effective_from: date, components: list) -> None:
    """Rates are only ever added, so past sales can always be explained."""
    access.require(db, ctx, "taxes.edit")
    require_category(db, category_id)
    if db.scalar(select(TaxRateSet.id).where(TaxRateSet.category_id == category_id,
                                             TaxRateSet.effective_from == effective_from)):
        raise AppError(409, "rate_exists", "There is already a rate starting on that date")
    db.add(TaxRateSet(tenant_id=ctx.tenant_id, category_id=category_id, effective_from=effective_from,
                      components=components))
    db.flush()
    audit.record(db, tenant_id=ctx.tenant_id, actor_id=ctx.user_id, action="tax_category.add_rate",
                 entity_type="tax_category", entity_id=category_id,
                 after={"effective_from": effective_from, "components": components}, ip=ctx.ip)


def create(db: Session, ctx: Ctx, name: str, effective_from: date, components: list) -> TaxCategory:
    access.require(db, ctx, "taxes.edit")
    if db.scalar(select(TaxCategory.id).where(TaxCategory.name == name)):
        raise AppError(409, "name_taken", "A tax category with this name already exists")
    row = TaxCategory(tenant_id=ctx.tenant_id, name=name)
    db.add(row)
    db.flush()
    add_rates(db, ctx, row.id, effective_from, components)
    return row


def listing(db: Session) -> list[dict]:
    rates: dict[UUID, list] = {}
    for r in db.scalars(select(TaxRateSet).order_by(TaxRateSet.effective_from)):
        rates.setdefault(r.category_id, []).append(
            {"effective_from": r.effective_from, "components": r.components})
    return [{"id": c.id, "name": c.name, "rates": rates.get(c.id, [])}
            for c in db.scalars(select(TaxCategory).order_by(TaxCategory.name))]
