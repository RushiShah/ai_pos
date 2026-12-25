"""Modules do not take money. They raise a bill, an open sales order the till already knows how to collect."""
from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.catalog.models import Product
from app.core.ids import new_id
from app.core.reference import minor_units
from app.customers.models import Customer
from app.payments import service as payments
from app.sales.models import Sale, SalesDocument
from app.settings_ import service as settings
from app.tax import service as tax
from app.tax.engine import calculate
from app.tenants.models import Tenant


BILLING_MODULES = {"restaurant", "salon", "repair", "gym", "wholesale", "hospitality"}


def service_product(db: Session, tenant_id: UUID, name: str, sku: str) -> Product:
    """A product for a charge that is not on any price list: a service charge, a no-show fee."""
    found = db.scalar(select(Product).where(Product.sku == sku))
    if found:
        return found
    row = Product(tenant_id=tenant_id, name=name, sku=sku, type="service", price=Decimal(0), track_stock=False)
    db.add(row)
    db.flush()
    return row


def total_of(db: Session, tenant_id: UUID, lines: list, customer_id: UUID | None) -> Decimal:
    """What the till will ask for, tax included, for (product, quantity, price) lines."""
    customer = customer_id and db.get(Customer, customer_id)
    exempt = bool(customer and customer.tax_exempt)
    priced = [{"quantity": quantity, "unit_price": price, "discount": Decimal(0),
               "components": [] if exempt or not product.tax_category_id
               else tax.components_for(db, product.tax_category_id, date.today())}
              for product, quantity, price in lines]
    currency = db.get(Tenant, tenant_id).currency
    return calculate(priced, inclusive=settings.get(db, "tax.prices_include_tax"),
                     rounding=settings.get(db, "tax.rounding_mode"), level=settings.get(db, "tax.rounding_level"),
                     minor_units=minor_units(currency)).total


def raise_bill(db: Session, tenant_id: UUID, actor_id: UUID, branch_id: UUID, lines: list, *,
               customer_id: UUID | None = None, note: str = "", salesperson_id: UUID | None = None) -> SalesDocument:
    """`lines` are (product, quantity, unit price). The same item at the same price becomes one line."""
    merged: dict[tuple, list] = {}
    for product, quantity, price in lines:
        row = merged.setdefault((product.id, price), [product, Decimal(0), price])
        row[1] += quantity
    kept = list(merged.values())
    db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(f"{tenant_id}:order", 0))))
    sequence = db.scalar(select(func.coalesce(func.max(SalesDocument.sequence), 0))
                         .where(SalesDocument.kind == "order")) + 1
    row = SalesDocument(
        id=new_id(), tenant_id=tenant_id, kind="order", sequence=sequence, number=f"SO-{sequence:06d}",
        branch_id=branch_id, cashier_id=actor_id, customer_id=customer_id, salesperson_id=salesperson_id,
        lines=[{"product_id": str(p.id), "name": p.name, "quantity": plain(q), "unit_price": f"{price:.4f}",
                "choices": []} for p, q, price in kept],
        total=total_of(db, tenant_id, kept, customer_id), note=note)
    db.add(row)
    db.flush()
    audit.record(db, tenant_id=tenant_id, actor_id=actor_id, action="document.create",
                 entity_type="sales_document", entity_id=row.id, after={"number": row.number, "note": note})
    return row


def plain(value: Decimal) -> str:
    return f"{value:.3f}".rstrip("0").rstrip(".") or "0"


def state(db: Session, document_id: UUID | None) -> str:
    """"" (no bill or cancelled), "billed" (waiting at the till) or "paid" (it became a sale)."""
    document = document_id and db.get(SalesDocument, document_id)
    if not document or document.status == "cancelled":
        return ""
    return "paid" if document.status == "converted" else "billed"


def summary(db: Session, document: SalesDocument) -> dict:
    return {"document_id": document.id, "number": document.number,
            "total": payments.money(db, document.tenant_id, document.total)}
