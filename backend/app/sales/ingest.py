"""Accept a till's sale exactly once. A sale that happened is never refused: disagreements are flagged."""
import hashlib
import json
from datetime import timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.access import service as access
from app.audit import service as audit
from app.catalog import pricing
from app.catalog.models import BundleComponent, Product
from app.catalog.schemas import BUNDLES
from app.core.errors import AppError, not_found
from app.core.model import now
from app.org.models import Register, Warehouse
from app.pos.devices import Till
from app.sales.models import Sale, SaleLine, SaleNote
from app.sales.schemas import SaleIn
from app.stock import service as stock
from app.tax import service as tax
from app.tax.engine import calculate
from app.tenants.models import Tenant
from app.core.context import Ctx
from app.users.models import User


def _hash(data: SaleIn) -> str:
    return hashlib.sha256(json.dumps(data.model_dump(mode="json"), sort_keys=True).encode()).hexdigest()


def _totals_match(data: SaleIn) -> bool:
    o = data.options
    try:
        got = calculate([line.model_dump() for line in data.lines], inclusive=o.inclusive, rounding=o.rounding,
                        level=o.level, minor_units=o.minor_units, order_discount=data.order_discount,
                        cash_step=o.cash_step)
    except ValueError:
        return False
    want = data.totals
    return (got.net, got.total, got.payable) == (want.net, want.total, want.payable) and got.taxes == want.taxes


def _same_taxes(sold: list, expected: list) -> bool:
    def key(c):
        return c["name"], Decimal(str(c["rate"])), bool(c.get("compound"))

    return [key(c.model_dump()) for c in sold] == [key(c) for c in expected]


def _flags(db: Session, till: Till, data: SaleIn, products: dict, branch_id) -> set[str]:
    flags = set()
    tenant = db.get(Tenant, till.tenant_id)
    if till.revoked:
        flags.add("device_revoked")
    if data.sold_at > now() + timedelta(minutes=10):
        flags.add("clock_wrong")
    if data.currency != tenant.currency:
        flags.add("currency_differs")
    if not _totals_match(data):
        flags.add("totals_differ")
    if data.tendered < data.totals.payable:
        flags.add("underpaid")

    cashier = db.get(User, data.cashier_id)
    ctx = Ctx(till.tenant_id, data.cashier_id, None, None)
    scope = access.Scope("register", till.register_id)
    if cashier.status != "active" or not access.can(db, ctx, "sales.create", scope):
        flags.add("cashier_not_permitted")
    elif (data.order_discount or any(line.discount for line in data.lines)) and not access.can(
            db, ctx, "sales.approve", scope):
        flags.add("discount_not_permitted")

    day = data.sold_at.astimezone(ZoneInfo(tenant.timezone)).date()  # the business's own calendar
    for line in data.lines:
        product = products[line.product_id]
        if product.archived_at:
            flags.add("product_archived")
        if line.unit_price != pricing.price_for(db, product, branch_id=branch_id, quantity=line.quantity,
                                                at=data.sold_at):
            flags.add("price_differs")
        expected = tax.components_for(db, product.tax_category_id, day) if product.tax_category_id else []
        if not _same_taxes(line.components, expected):
            flags.add("tax_differs")
    return flags


def _deductions(db: Session, data: SaleIn, products: dict):
    """(product, quantity) pairs that leave stock, with bundles broken into their parts."""
    for line in data.lines:
        product = products[line.product_id]
        if product.type not in BUNDLES:
            yield product, line.quantity
            continue
        for part in db.scalars(select(BundleComponent).where(BundleComponent.bundle_id == product.id)):
            if part.group_name is None or part.product_id in line.choices:
                yield db.get(Product, part.product_id), part.quantity * line.quantity


def ingest(db: Session, till: Till, data: SaleIn) -> tuple[Sale | None, str | None]:
    """Returns (sale, None), or (None, message) when the id is already used by different contents."""
    db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(str(data.id), 0))))
    digest = _hash(data)
    existing = db.scalar(select(Sale).where(Sale.id == data.id))
    if existing:
        if existing.payload_hash == digest:
            return existing, None
        db.add(SaleNote(tenant_id=till.tenant_id, sale_id=data.id, kind="conflict", detail=data.model_dump(mode="json")))
        return None, "A different sale already has this ID. It was kept for review."

    if db.get(User, data.cashier_id) is None:
        raise not_found()
    products = {}
    for line in data.lines:
        product = db.get(Product, line.product_id)
        if product is None:
            raise not_found()
        products[product.id] = product

    register = db.get(Register, till.register_id)
    flags = _flags(db, till, data, products, register.branch_id)
    sale = Sale(id=data.id, tenant_id=till.tenant_id, number=data.number, branch_id=register.branch_id,
                register_id=register.id, device_id=till.device_id, cashier_id=data.cashier_id, sold_at=data.sold_at,
                currency=data.currency, total=data.totals.payable, tendered=data.tendered,
                payload=data.model_dump(mode="json"), payload_hash=digest, flags=[])

    warehouse = db.scalar(select(Warehouse).where(Warehouse.branch_id == register.branch_id,
                                                  Warehouse.archived_at.is_(None)).order_by(Warehouse.id).limit(1))
    short = False
    for product, quantity in _deductions(db, data, products):
        quantity = quantity.quantize(Decimal("0.001"))
        if not product.track_stock or not quantity:
            continue
        if warehouse is None:
            flags.add("no_warehouse")
            break
        stock.record(db, till.tenant_id, data.cashier_id, product.id, warehouse.id, "sell",
                     quantity, f"Sale {data.number}", source=("sale", data.id),
                     allow_negative=True)
        short = short or stock.on_hand(db, product.id, warehouse.id) < 0
    if short:
        flags.add("stock_negative")

    sale.flags = sorted(flags)
    db.add(sale)
    db.flush()
    db.add_all(SaleLine(tenant_id=till.tenant_id, sale_id=sale.id,
                        **line.model_dump(exclude={"choices", "components"}),
                        components=[c.model_dump(mode="json") for c in line.components]) for line in data.lines)
    audit.record(db, tenant_id=till.tenant_id, actor_id=data.cashier_id, action="sale.complete", entity_type="sale",
                 entity_id=sale.id, after={"number": sale.number, "total": str(sale.total), "flags": sale.flags})
    return sale, None
