"""What each kind of connection does. Each action checks first, then calls the service, then records the effect,
so a service that does not answer leaves nothing half done."""
from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.catalog import pricing
from app.catalog.models import Product
from app.connectors import mock
from app.connectors.models import Connection, ConnectionRun
from app.core.errors import not_found
from app.customers.models import Customer
from app.finance import service as finance
from app.modules import billing, common
from app.orders import service as orders
from app.orders.models import Channel, Order
from app.org.models import Branch
from app.payments import service as payments

ORDER_KINDS = {"delivery": ("marketplace", "delivery"), "store": ("online", "ship")}  # channel kind, fulfilment
ACTIONS = {"receive": ("delivery", "store"), "publish": ("store",), "book": ("courier",), "track": ("courier",),
           "send": ("accounting", "payroll"), "status": ("delivery", "store")}


def run(db: Session, connection: Connection, action: str, params: dict, actor_id: UUID,
        allowed: set | None = None) -> ConnectionRun:
    """Do one action. A service that fails is recorded on the run; a request that makes no sense is an error."""
    if connection.kind not in ACTIONS[action]:
        raise common.invalid(f"A {connection.kind} connection cannot {action}")
    common.lock(db, f"connections:{connection.tenant_id}")
    try:
        if action == "send":
            work = _journal if connection.kind == "accounting" else _payroll
        else:
            work = {"receive": _receive, "publish": _publish, "book": _book, "track": _track, "status": _status}[action]
        summary, detail = work(db, connection, params, actor_id, allowed)
        status, error = "done", ""
    except mock.Unavailable as failure:
        summary, detail, status, error = f"Could not {action}", {}, "failed", str(failure)
    connection.last_error = error
    row = ConnectionRun(tenant_id=connection.tenant_id, connection_id=connection.id, action=action, status=status,
                        summary=summary, error=error, params=params, detail=detail, retried=False)
    db.add(row)
    db.flush()
    return row


def order_moved(db: Session, order: Order, actor_id: UUID) -> None:
    """Tell the app or store an order came from how it is getting on. Its failure never holds the order up."""
    if order.test:
        return
    for link in db.scalars(select(Connection).where(Connection.channel_id == order.channel_id,
                                                    Connection.kind.in_(list(ORDER_KINDS)))):
        run(db, link, "status", {"order_id": str(order.id), "status": order.status}, actor_id)


def _status(db, link, params, actor_id, allowed):
    order = db.get(Order, UUID(params["order_id"]))
    reference = mock.call(link, f"status:{order.id}:{params['status']}")
    return f"{order.number} is {params['status']}", {"reference": reference}


def _sellable(db: Session) -> list[Product]:
    return list(db.scalars(select(Product).where(Product.archived_at.is_(None), Product.sku != "")
                           .order_by(Product.name, Product.id).limit(500)))


def _receive(db, link, params, actor_id, allowed):
    """The simulator makes up the next order from the catalogue, as the app would send it."""
    number = db.scalar(select(func.count()).select_from(Order).where(Order.channel_id == link.channel_id)) + 1
    mock.call(link, f"receive:{number}")
    products = _sellable(db)
    if not products:
        raise common.invalid("Add a product with a SKU first")
    product = products[(number - 1) % len(products)]
    order = orders.create(db, link.tenant_id, actor_id, orders.OrderIn(
        channel_id=link.channel_id, external_id=f"{link.kind.upper()}-{number:04d}",
        fulfilment=ORDER_KINDS[link.kind][1], paid=True, address=f"{number} Simulated Street",
        customer={"name": f"{link.name} customer {number}", "email": f"{link.kind}-{number}@example.invalid"},
        lines=[{"product_id": product.id, "quantity": "1"}]))
    return f"Received {order.external_id} as {order.number}", {"order_id": str(order.id)}


def _publish(db, link, params, actor_id, allowed):
    mock.call(link, "publish")
    channel = db.get(Channel, link.channel_id)
    stock = [orders._free(db, b) for b in db.scalars(select(Branch.id))]
    items = []
    for product in _sellable(db):
        price = pricing.price_for(db, product, quantity=1, customer_group=channel.price_group,
                                  branch_id=db.scalar(select(Branch.id).order_by(Branch.id).limit(1)))
        free = sum(level[product.id] for level in stock if level is not None)  # computed on demand
        items.append({"sku": product.sku, "name": product.name,
                      "price": payments.money(db, link.tenant_id, price),
                      "available": billing.plain(free) if product.track_stock else None})
    return f"Sent {len(items)} products with prices and stock", {"items": items}


def _parcel(db, params, allowed) -> Order:
    order = db.get(Order, UUID(params["order_id"]), with_for_update=True)
    if order is None or (allowed is not None and order.branch_id not in allowed):
        raise not_found()
    return order


def _book(db, link, params, actor_id, allowed):
    order = _parcel(db, params, allowed)
    if order.fulfilment == "collect" or order.test or order.status in ("cancelled", "delivered", "collected"):
        raise common.conflict("There is nothing to send for this order")
    if order.tracking:
        raise common.conflict(f"Already booked with {order.carrier}: {order.tracking}")
    tracking = mock.call(link, f"book:{order.id}")
    order.carrier, order.tracking = link.name, tracking
    customer = order.customer_id and db.get(Customer, order.customer_id)
    label = "\n".join([link.name, tracking, order.number, customer.name if customer else "", order.address])
    return f"Booked {order.number}: {tracking}", {"tracking": tracking, "label": label}


def _track(db, link, params, actor_id, allowed):
    """Each look finds the parcel one step further on: collected from you, then delivered."""
    order = _parcel(db, params, allowed)
    if order.carrier != link.name:
        raise common.conflict("This order is not booked with this courier")
    after = {"ready": "shipped", "shipped": "delivered"}.get(order.status)
    if after is None:
        raise common.conflict("Pick and pack the order first" if order.status in ("placed", "picking")
                              else f"The order is already {order.status}")
    mock.call(link, f"track:{order.id}:{after}")
    orders.move(db, link.tenant_id, actor_id, order, after)
    return f"{order.number}: {after}", {"status": after}


def _done(db: Session, **where) -> list[ConnectionRun]:
    return list(db.scalars(select(ConnectionRun).join(Connection, Connection.id == ConnectionRun.connection_id)
                           .where(ConnectionRun.status == "done", ConnectionRun.action == "send",
                                  *[getattr(Connection, k) == v for k, v in where.items()])))


def _journal(db, link, params, actor_id, allowed):
    """Journal lines not sent before, under the accounts' names in the other system."""
    names = link.config.get("accounts", {})
    sent = {ref for r in _done(db, id=link.id) for ref in r.detail["refs"]}
    lines, refs = [], set()
    for on, entry, description, account, debit, credit in finance.journal(
            db, link.tenant_id, date.fromisoformat(params["start"]), date.fromisoformat(params["end"])):
        ref = f"{on}|{entry}|{description}"
        if ref not in sent:
            refs.add(ref)
            lines.append({"date": on, "entry": entry, "description": description,
                          "account": names.get(account, account), "debit": debit, "credit": credit})
    reference = mock.call(link, f"journal:{sorted(refs)}")
    return (f"Sent {len(refs)} journal entries",
            {"reference": reference, "entries": len(refs), "lines": lines, "refs": sorted(refs)})


def _payroll(db, link, params, actor_id, allowed):
    """Hours, commission and tips out; payslips back. Gross pay only."""
    from app.staff.router import payroll_rows

    start, end = date.fromisoformat(params["start"]), date.fromisoformat(params["end"])
    for r in _done(db, kind="payroll"):  # through any payroll connection: a day is paid once
        if date.fromisoformat(r.params["start"]) <= end and date.fromisoformat(r.params["end"]) >= start:
            raise common.conflict(f"{r.params['start']} to {r.params['end']} was already sent to payroll")
    rows = payroll_rows(db, link.tenant_id, start, end, allowed)
    reference = mock.call(link, f"payroll:{start}:{end}")
    slips = [{"name": r["name"], "pay_reference": r["pay_reference"], "hours": str(r["hours"]),
              "base_pay": r["base_pay"], "commission": r["commission"], "tips": r["tips"],
              "gross": payments.money(db, link.tenant_id,
                                      sum(Decimal(r[k] or 0) for k in ("base_pay", "commission", "tips")))}
             for r in rows]
    return (f"Payslips for {len(slips)} people, {start} to {end}",
            {"reference": reference, "payslips": slips,
             "note": "Simulated gross pay with no deductions: this is not a statutory payroll calculation."})
