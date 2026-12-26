"""Orders from outside the shop: allocated to a branch, picked, handed over, and recorded as ordinary sales."""
import hashlib
import json
from datetime import date
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.platform import flags
from app.audit import service as audit
from app.catalog import pricing
from app.catalog.models import Product
from app.core.errors import AppError, not_found
from app.core.ids import new_id
from app.core.model import now
from app.core.reference import minor_units
from app.core.types import Quantity
from app.customers import router as customers
from app.customers.models import Customer
from app.integrations import webhooks
from app.modules import billing, common
from app.notify import service as notify
from app.orders.models import Channel, Order
from app.org.models import Branch, Device, Register, Warehouse
from app.payments import service as payments
from app.payments.models import Payment, Refund
from app.pos.devices import Till
from app.sales import ingest
from app.sales.models import Sale, SalesDocument
from app.sales.schemas import SaleIn
from app.settings_ import service as settings
from app.stock import operations
from app.stock import service as stock
from app.tax import service as tax
from app.tax.engine import calculate
from app.tenants.models import Tenant

MOVES = {"placed": ("picking", "cancelled"), "picking": ("ready", "cancelled"),
         "ready": ("collected", "shipped", "cancelled"), "shipped": ("delivered",)}


class LineIn(BaseModel):
    product_id: UUID | None = None
    sku: str | None = Field(None, max_length=64)
    quantity: Quantity

    @model_validator(mode="after")
    def named(self):
        if not (self.product_id or self.sku):
            raise ValueError("Give a product ID or SKU")
        return self


class Buyer(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    phone: str = Field("", max_length=50)
    email: str = Field("", max_length=200)


class OrderIn(BaseModel):
    channel_id: UUID
    external_id: str | None = Field(None, max_length=100)
    fulfilment: str = Field(pattern="^(collect|ship|delivery)$")
    branch_id: UUID | None = None  # chosen by stock when not given
    customer: Buyer
    address: str = Field("", max_length=500)
    lines: list[LineIn] = Field(min_length=1, max_length=200)
    paid: bool = False  # already paid through the channel
    payment_reference: str = Field("", max_length=100)


def _free(db: Session, branch_id: UUID) -> dict | None:
    """What the branch can still promise, by product id. None when it has nowhere to sell from."""
    warehouse = db.scalar(select(Warehouse).where(Warehouse.branch_id == branch_id, Warehouse.purpose == "sellable",
                                                  Warehouse.archived_at.is_(None)).order_by(Warehouse.id).limit(1))
    if warehouse is None:
        return None
    held = operations.reserved(db, warehouse)
    return _Free(db, warehouse.id, held)


class _Free(dict):
    def __init__(self, db, warehouse_id, held):
        super().__init__()
        self.db, self.warehouse_id, self.held = db, warehouse_id, held

    def __missing__(self, product_id):
        return stock.on_hand(self.db, product_id, self.warehouse_id) - self.held.get(str(product_id), Decimal(0))


def allocate(db: Session, wanted: list[tuple[Product, Decimal]]) -> tuple[Branch, bool]:
    """The first branch with everything; otherwise the one with most, marked short."""
    branches = db.scalars(select(Branch).where(Branch.archived_at.is_(None)).order_by(Branch.created_at, Branch.id)).all()
    best, score = branches[0], -1
    for branch in branches:
        free = _free(db, branch.id)
        if free is None:
            continue
        have = sum(not p.track_stock or free[p.id] >= q for p, q in wanted)
        if have > score:
            best, score = branch, have
    return best, score < len(wanted)


def show(db: Session, order: Order) -> dict:
    customer = order.customer_id and db.get(Customer, order.customer_id)
    if order.refunded:
        paid = "refunded"
    else:
        document = order.document_id and db.get(SalesDocument, order.document_id)
        held = payments.paid(db, document_id=order.document_id) if order.document_id else Decimal(0)
        paid = "paid" if order.sale_id or (document and (document.status == "converted" or held >= order.total)) else "unpaid"
    sale = order.sale_id and db.get(Sale, order.sale_id)
    return {"id": order.id, "number": order.number, "external_id": order.external_id, "test": order.test,
            "channel": db.get(Channel, order.channel_id).name, "branch_id": order.branch_id,
            "branch": db.get(Branch, order.branch_id).name, "fulfilment": order.fulfilment, "status": order.status,
            "customer": customer.name if customer else None, "phone": customer.phone if customer else None,
            "address": order.address, "carrier": order.carrier, "tracking": order.tracking, "lines": order.lines,
            "total": payments.money(db, order.tenant_id, order.total), "payment": paid, "short": order.short,
            "sale_number": sale.number if sale else None, "created_at": order.created_at}


def _announce(db: Session, order: Order, event: str) -> None:
    webhooks.emit(db, order.tenant_id, event, {"id": order.id, "number": order.number,
                                               "external_id": order.external_id, "status": order.status,
                                               "tracking": order.tracking, "test": order.test})


def _tell(db: Session, order: Order, key: str) -> None:
    customer = order.customer_id and db.get(Customer, order.customer_id)
    if customer and not order.test:
        notify.customer(db, order.tenant_id, key, phone=customer.phone, email=customer.email,
                        business=db.get(Tenant, order.tenant_id).name, number=order.number,
                        total=payments.money(db, order.tenant_id, order.total),
                        tracking=f"{order.carrier} {order.tracking}".strip())


def create(db: Session, tenant_id: UUID, actor_id: UUID, data: OrderIn, *, test: bool = False) -> Order:
    channel = db.get(Channel, data.channel_id)
    if channel is None or not channel.active:
        raise not_found()
    digest = hashlib.sha256(json.dumps(data.model_dump(mode="json", exclude_defaults=True),
                                       sort_keys=True).encode()).hexdigest()
    common.lock(db, f"orders:{tenant_id}")
    flags.require(db, "online_orders")
    if data.external_id:  # a channel resending is the same order, or a mistake worth hearing about
        found = db.scalar(select(Order).where(Order.channel_id == channel.id, Order.external_id == data.external_id,
                                              Order.test == test))
        if found:
            if found.body_hash != digest:
                raise AppError(409, "order_conflict", "A different order already has this external ID")
            return found
    if data.fulfilment != "collect" and not data.address.strip():
        raise common.invalid("Give the delivery address")
    if data.fulfilment == "ship" and not data.paid:
        raise common.invalid("Shipped orders are paid before they are sent")
    wanted = []
    for line in data.lines:
        product = db.get(Product, line.product_id) if line.product_id else db.scalar(
            select(Product).where(func.lower(Product.sku) == line.sku.lower()))
        if product is None or product.archived_at:
            raise common.invalid(f"No product {line.sku or line.product_id}")
        wanted.append((product, line.quantity))
    if data.branch_id:
        branch = db.get(Branch, data.branch_id)
        if branch is None:
            raise not_found()
        free = _free(db, branch.id)
        short = any(p.track_stock and (free is None or free[p.id] < q) for p, q in wanted)
    else:
        branch, short = allocate(db, wanted)
    buyer = None
    if not test:
        buyer = data.customer.phone and customers.by_phone(db, data.customer.phone)
        if not buyer and data.customer.email:
            buyer = db.scalar(select(Customer).where(func.lower(Customer.email) == data.customer.email.lower(),
                                                     Customer.merged_into.is_(None)).limit(1))
        if not buyer:
            buyer = Customer(tenant_id=tenant_id, name=data.customer.name, phone=data.customer.phone or None,
                             email=data.customer.email or None)
            db.add(buyer)
            db.flush()
    priced = [(p, q, pricing.price_for(db, p, branch_id=branch.id, quantity=q, customer_group=channel.price_group))
              for p, q in wanted]
    total = billing.total_of(db, tenant_id, priced, buyer.id if buyer else None)
    count = db.scalar(select(func.count()).select_from(Order))
    order = Order(tenant_id=tenant_id, number=f"ON-{count + 1:05d}", channel_id=channel.id, branch_id=branch.id,
                  external_id=data.external_id, body_hash=digest, fulfilment=data.fulfilment, status="placed",
                  customer_id=buyer.id if buyer else None, address=data.address, total=total, short=short, test=test,
                  lines=[{"product_id": str(p.id), "name": p.name, "quantity": billing.plain(q),
                          "unit_price": f"{price:.4f}"} for p, q, price in priced])
    db.add(order)
    db.flush()
    if not test:
        document = billing.raise_bill(db, tenant_id, actor_id, branch.id, priced, customer_id=buyer.id,
                                      note=f"{order.number} {channel.name}")
        order.document_id = document.id
        if data.paid:  # the channel took the money; simulated gateway reference
            payments.receive(db, tenant_id, method="online", amount=total, branch_id=branch.id,
                             received_by=actor_id, reference=data.payment_reference or f"SIM-{new_id().hex[-8:]}",
                             document_id=document.id)
        notify.staff(db, tenant_id, "sales.create", "order", f"New order {order.number}",
                     f"{channel.name}: {payments.money(db, tenant_id, total)} to {data.fulfilment}",
                     link="/orders", branch_id=branch.id)
    audit.record(db, tenant_id=tenant_id, actor_id=actor_id, action="order.create", entity_type="online_order",
                 entity_id=order.id, after={"number": order.number, "test": test})
    _announce(db, order, "order.created")
    _tell(db, order, "order.placed")
    db.flush()
    return order


def _web_till(db: Session, tenant_id: UUID, branch_id: UUID) -> Till:
    """Web sales are recorded against a register of their own. Its device has no token, so nobody can sign in as it."""
    register = db.scalar(select(Register).where(Register.branch_id == branch_id, Register.code == "WEB"))
    if register is None:
        register = Register(tenant_id=tenant_id, branch_id=branch_id, name="Online", code="WEB")
        db.add(register)
        db.flush()
    device = db.scalar(select(Device).where(Device.register_id == register.id, Device.token_hash.is_(None)))
    if device is None:
        device = Device(tenant_id=tenant_id, register_id=register.id, name="Online orders", number=1,
                        device_code=f"WEB-{new_id().hex[-8:].upper()}")
        db.add(device)
        db.flush()
    return Till(tenant_id, device.id, register.id, False)


def record_sale(db: Session, order: Order, actor_id: UUID) -> None:
    """A prepaid order handed over without a till: the server records it as the till would."""
    till = _web_till(db, order.tenant_id, order.branch_id)
    tenant = db.get(Tenant, order.tenant_id)
    branch = db.get(Branch, order.branch_id)
    customer = db.get(Customer, order.customer_id)
    places = minor_units(tenant.currency)
    lines = []
    for line in order.lines:
        product = db.get(Product, UUID(line["product_id"]))
        taxes = [] if customer.tax_exempt or not product.tax_category_id else tax.components_for(
            db, product.tax_category_id, date.today())
        lines.append({"product_id": product.id, "name": line["name"], "sku": product.sku, "quantity": line["quantity"],
                      "unit_price": line["unit_price"], "discount": 0, "components": taxes})
    options = {"inclusive": settings.get(db, "tax.prices_include_tax"), "rounding": settings.get(db, "tax.rounding_mode"),
               "level": settings.get(db, "tax.rounding_level"), "minor_units": places, "cash_step": 0}
    draft = SaleIn(id=new_id(), number=f"{branch.code}-WEB-{order.number}", cashier_id=actor_id, sold_at=now(),
                   currency=tenant.currency, lines=lines, options=options, tendered=0,
                   totals={"net": 0, "taxes": {}, "total": 0, "payable": 0})
    totals = calculate([x.model_dump() for x in draft.lines], inclusive=options["inclusive"],
                       rounding=options["rounding"], level=options["level"], minor_units=places)
    body = draft.model_dump() | {
        "totals": {"net": totals.net, "taxes": totals.taxes, "total": totals.total, "payable": totals.payable},
        "document_id": order.document_id, "customer": {"id": customer.id, "name": customer.name},
        "channel": "delivery" if order.fulfilment == "delivery" else "online"}
    sale, _ = ingest.ingest(db, till, SaleIn.model_validate(body))
    order.sale_id = sale.id


def move(db: Session, tenant_id: UUID, actor_id: UUID, order: Order, status: str, *, carrier: str = "",
         tracking: str = "", reason: str = "") -> Order:
    if order.test:
        raise common.conflict("This is a test order; it cannot be fulfilled")
    if status not in MOVES.get(order.status, ()) or (status == "shipped" and order.fulfilment == "collect") or (
            status == "collected" and order.fulfilment != "collect"):
        raise common.conflict(f"A {order.fulfilment} order that is {order.status} cannot become {status}")
    document = db.get(SalesDocument, order.document_id, with_for_update=True)
    held = payments.paid(db, document_id=document.id)
    if document.status == "converted" and not order.sale_id:
        order.sale_id = document.sale_id
    if status in ("shipped", "collected") and not order.sale_id:
        if held < order.total:
            raise common.conflict("Take payment at the till first")
        record_sale(db, order, actor_id)
    if status == "cancelled":
        if order.sale_id:
            raise common.conflict("It has been sold; take a return instead")
        for payment in db.scalars(select(Payment).where(Payment.document_id == document.id)).all():
            db.add(Refund(tenant_id=tenant_id, branch_id=order.branch_id, made_by=actor_id, method=payment.method,
                          amount=payment.amount, document_id=document.id, reference=payment.reference))
            order.refunded = True
        document.status = "cancelled"
    order.status = status
    order.carrier, order.tracking = carrier or order.carrier, tracking or order.tracking
    db.flush()
    audit.record(db, tenant_id=tenant_id, actor_id=actor_id, action=f"order.{status}", entity_type="online_order",
                 entity_id=order.id, after={"reason": reason, "tracking": order.tracking})
    _announce(db, order, "order.status")
    from app.connectors import service as connectors  # here, as connectors places and moves orders

    connectors.order_moved(db, order, actor_id)
    if status in ("ready", "shipped"):
        _tell(db, order, f"order.{status}")
    db.flush()
    return order
