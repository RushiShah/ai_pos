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
from app.integrations import webhooks
from app.catalog import pricing
from app.catalog.models import BundleComponent, Product
from app.catalog.schemas import BUNDLES
from app.core.errors import AppError, not_found
from app.core.model import now
from app.customers import service as loyalty
from app.customers import router as customers
from app.customers.models import Customer
from app.settings_ import service as settings
from app.org.models import Branch, Register, Warehouse
from app.payments import service as payments
from app.payments.models import Authorisation
from app.pharmacy.models import Restriction
from app.pos.devices import Till
from app.promotions import service as promotions
from app.sales.models import Sale, SaleLine, SaleNote, SalesDocument
from app.sales.schemas import CustomerRef, SaleIn
from app.shifts import service as shifts
from app.shifts.models import Shift
from app.staff import service as staff
from app.stock import service as stock
from app.tax import service as tax
from app.tax.engine import for_buyer, calculate
from app.tenants.models import Tenant
from app.core.context import Ctx
from app.users.models import User


def canonical(data: SaleIn) -> str:
    """What makes a resend "the same sale". Defaults are left out, so adding a field later changes nothing."""
    return json.dumps(data.model_dump(mode="json", exclude_defaults=True), sort_keys=True)


def _hash(data: SaleIn) -> str:
    return hashlib.sha256(canonical(data).encode()).hexdigest()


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


def find_customer(db: Session, tenant_id, ref: CustomerRef | None) -> Customer | None:
    """The buyer named by a till, creating one it added while offline."""
    if ref is None:
        return None
    found = (ref.id and loyalty.resolve(db, ref.id)) or (ref.phone and customers.by_phone(db, ref.phone))
    if found or not ref.name.strip():
        return found or None
    row = Customer(tenant_id=tenant_id, name=ref.name.strip(), phone=ref.phone.strip() or None,
                   **({"id": ref.id} if ref.id else {}))
    db.add(row)
    db.flush()
    return row


def may(db: Session, tenant_id, user_id, permission: str, scope) -> bool:
    user = user_id and db.get(User, user_id)
    return bool(user) and user.status == "active" and access.can(
        db, Ctx(tenant_id, user_id, None, None), permission, scope)


def _discount_percent(data: SaleIn, offered: Decimal) -> Decimal:
    """What the cashier gave away by hand, leaving out the business's own offers."""
    gross = sum((line.quantity * line.unit_price for line in data.lines), Decimal(0))
    given = sum((line.discount for line in data.lines), data.order_discount) - offered
    return given * 100 / gross if gross else Decimal(100 if given else 0)


def _quoted(db: Session, data: SaleIn, branch_id) -> tuple[SalesDocument | None, list]:
    """The open quote or order this sale came from, and the prices it still guarantees."""
    if data.document_id is None:
        return None, []
    document = db.get(SalesDocument, data.document_id, with_for_update=True)
    if document is None or document.status != "open" or document.branch_id != branch_id:
        return None, []
    valid = timedelta(days=settings.get(db, "sales.quote_valid_days"))
    return document, document.lines if data.sold_at <= document.created_at + valid else []


def _honoured(line, lines: list, quoted: list) -> bool:
    """The quoted price, for no more of the product than was quoted, at that price or altogether."""
    same = [q for q in quoted if q["product_id"] == str(line.product_id)]
    at_price = sum((Decimal(q["quantity"]) for q in same if Decimal(q["unit_price"]) == line.unit_price), Decimal(0))
    units = [(o.quantity, o.unit_price) for o in lines if o.product_id == line.product_id]
    return (at_price > 0 and sum(q for q, price in units if price == line.unit_price) <= at_price
            and sum(q for q, _ in units) <= sum(Decimal(q["quantity"]) for q in same))


def _flags(db: Session, till: Till, data: SaleIn, products: dict, branch_id, customer, quoted: list,
           offered: Decimal) -> set[str]:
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
    scope = access.Scope("register", till.register_id)
    if not may(db, till.tenant_id, data.cashier_id, "sales.create", scope):
        flags.add("cashier_not_permitted")
    approved = any(may(db, till.tenant_id, who, "sales.approve", scope)
                   for who in (data.cashier_id, data.approved_by))
    limit = settings.get(db, "pos.discount_limit_percent", branch_id=branch_id)
    if not approved and _discount_percent(data, offered) > limit:
        flags.add("discount_not_permitted")

    day = data.sold_at.astimezone(ZoneInfo(db.get(Branch, branch_id).timezone)).date()  # the shop's own calendar
    for line in data.lines:
        product = products[line.product_id]
        if product.archived_at:
            flags.add("product_archived")
        listed = pricing.price_for(db, product, branch_id=branch_id, quantity=line.quantity, at=data.sold_at,
                                   customer_group=customer.price_group if customer else None)
        if line.override:
            if not approved:
                flags.add("override_not_permitted")
        elif line.unit_price != listed and not _honoured(line, data.lines, quoted):
            flags.add("price_differs")
        expected = [] if not product.tax_category_id else tax.components_for(db, product.tax_category_id, day)
        if customer:
            expected = for_buyer(expected, exempt=customer.tax_exempt, reverse_charge=customer.reverse_charge,
                                 home=settings.get(db, "tax.region", branch_id=branch_id), region=customer.region)
        if not _same_taxes(line.components, expected):
            flags.add("tax_differs")
    # a customer serving themselves cannot take cash, give a discount or change a price
    if data.channel == "self_checkout" and (
            any(p.method == "cash" for p in data.payments) or (not data.payments and data.tendered > 0)
            or _discount_percent(data, offered) > 0 or any(line.override for line in data.lines)):
        flags.add("self_checkout_rule")
    return flags


def _restricted(db: Session, tenant_id, data: SaleIn, scope) -> set[str]:
    """A restricted item needs someone who may approve it, and a reference if it is on prescription."""
    rules = {r.product_id: r for r in db.scalars(select(Restriction))}
    checks = {c.line: c for c in data.checks}
    for n, line in enumerate(data.lines):
        rule, check = rules.get(line.product_id), checks.get(n)
        if rule and (check is None or (rule.prescription_required and not check.reference.strip())
                     or not may(db, tenant_id, check.confirmed_by, "sales.approve", scope)):
            return {"restricted_unchecked"}
    return set()


def _payments(db: Session, data: SaleIn, customer, document, branch_id, approved: bool):
    """What may be counted as received, the holds it uses up, and anything wrong."""
    deposit = payments.paid(db, document_id=document.id) if document else Decimal(0)
    owed = data.totals.payable - deposit
    flags, counted, holds = set(), [], []
    if not data.payments:  # a till that only takes cash
        cash = min(data.tendered, owed)
        if cash > 0:
            counted.append(("cash", cash, "", None))
        received, short = cash, cash < owed
    else:
        for payment in data.payments:
            if not payments.enabled(db, branch_id, payment.method):
                flags.add("method_not_allowed")
            if payment.method in payments.AUTHORISED:
                hold = payment.authorisation_id and db.scalar(select(Authorisation).where(
                    Authorisation.id == payment.authorisation_id).with_for_update())
                if (not hold or hold in holds or hold.status != "approved" or hold.method != payment.method
                        or hold.amount != payment.amount):
                    flags.add("payment_unconfirmed")
                    continue  # never counted as received
                holds.append(hold)
            counted.append((payment.method, payment.amount, payment.reference, payment.id))
        received = sum((c[1] for c in counted), Decimal(0))
        short = received < owed
    if max(received, 0) > owed:  # a deposit can already be more than the sale
        flags.add("overpaid")
    cash_missing = sum((p.amount for p in data.payments if p.method == "cash"), Decimal(0)) > data.tendered
    # leaving a balance is allowed for a known customer, with someone who may approve it
    if cash_missing or (short and not (customer and approved)):
        flags.add("underpaid")
    return counted, holds, flags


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
    customer = find_customer(db, till.tenant_id, data.customer)
    document, quoted = _quoted(db, data, register.branch_id)
    offered, wrong = promotions.check(db, data, products, register.branch_id, customer)
    flags = _flags(db, till, data, products, register.branch_id, customer, quoted, offered) | wrong
    if document and not {q["product_id"] for q in document.lines} & {str(i) for i in products}:
        document = None  # a sale with nothing from the quote is not that quote
    elif data.document_id and document is None:
        flags.add("document_already_used")
    approved = any(may(db, till.tenant_id, who, "sales.approve", access.Scope("register", till.register_id))
                   for who in (data.cashier_id, data.approved_by))
    counted, holds, problems = _payments(db, data, customer, document, register.branch_id, approved)
    flags |= problems
    flags |= _restricted(db, till.tenant_id, data, access.Scope("register", till.register_id))
    deposit = payments.paid(db, document_id=document.id) if document else Decimal(0)
    if customer and loyalty.over_limit(db, customer,
                                       data.totals.payable - deposit - sum((c[1] for c in counted), Decimal(0))):
        flags.add("credit_limit_exceeded")
    shift = data.shift_id and db.get(Shift, data.shift_id)
    if shift and shift.register_id != till.register_id:
        shift = None
    if data.shift_id and not shift:
        flags.add("unknown_shift")
    elif (not shift and shifts.used_on(db, till.register_id)
          and settings.get(db, "pos.require_shift", branch_id=register.branch_id)):
        flags.add("no_shift")
    sale = Sale(id=data.id, tenant_id=till.tenant_id, number=data.number, branch_id=register.branch_id,
                register_id=register.id, device_id=till.device_id, cashier_id=data.cashier_id, customer_id=customer and customer.id, sold_at=data.sold_at,
                currency=data.currency, total=data.totals.payable, tendered=data.tendered,
                payload=data.model_dump(mode="json"), payload_hash=digest, flags=[],
                shift_id=shift.id if shift else None)

    warehouse = db.scalar(select(Warehouse).where(Warehouse.branch_id == register.branch_id,
                                                  Warehouse.archived_at.is_(None),
                                                  Warehouse.purpose == "sellable").order_by(Warehouse.id).limit(1))
    short = False
    serials = {}
    for line in data.lines:
        serials.setdefault(line.product_id, []).extend(line.serials)
    for product, quantity in _deductions(db, data, products):
        quantity = quantity.quantize(Decimal("0.001"))
        if not product.track_stock or not quantity:
            continue
        if warehouse is None:
            flags.add("no_warehouse")
            break

        def sell(amount, **how):
            stock.record(db, till.tenant_id, data.cashier_id, product.id, warehouse.id, "sell",
                         amount, f"Sale {data.number}", source=("sale", data.id), allow_negative=True, **how)

        if product.tracking == "serial":
            # the unit the cashier named leaves; never guess which one went
            named = serials.get(product.id, [])
            left = quantity
            while named and left >= 1:
                batch = stock.find_batch(db, product.id, named.pop(0))
                if batch and stock.batch_on_hand(db, batch.id, warehouse.id) > 0:
                    sell(Decimal(1), batch_id=batch.id)
                    left -= 1
                else:
                    flags.add("serial_unknown")
                    sell(Decimal(1), pick=False)
                    left -= 1
            if left > 0:
                flags.add("serial_missing")
                sell(left, pick=False)
        else:
            sell(quantity)
        short = short or stock.on_hand(db, product.id, warehouse.id) < 0
    if short:
        flags.add("stock_negative")

    sale.flags = sorted(flags)
    if document:
        document.status, document.sale_id = "converted", data.id
    db.add(sale)
    db.flush()
    if document:
        payments.attach_deposits(db, document.id, sale.id)
    for method, amount, reference, id in counted:
        payments.receive(db, till.tenant_id, id=id, method=method, amount=amount, reference=reference,
                         branch_id=register.branch_id, register_id=register.id, received_by=data.cashier_id,
                         sale_id=sale.id, shift_id=sale.shift_id)
    for hold in holds:
        hold.status, hold.sale_id = "used", sale.id
    promotions.record(db, sale, data)
    named = data.salesperson_id and db.get(User, data.salesperson_id)
    served = document.salesperson_id if document else None  # whoever the bill was raised for
    staff.earn(db, sale, data, products, named.id if named else served or data.cashier_id)
    if customer:
        loyalty.earn(db, sale, customer)
    db.add_all(SaleLine(tenant_id=till.tenant_id, sale_id=sale.id,
                        **line.model_dump(exclude={"choices", "components", "override", "serials"}),
                        components=[c.model_dump(mode="json") for c in line.components]) for line in data.lines)
    audit.record(db, tenant_id=till.tenant_id, actor_id=data.cashier_id, action="sale.complete", entity_type="sale",
                 entity_id=sale.id, after={"number": sale.number, "total": str(sale.total), "flags": sale.flags,
                                             "approved_by": data.approved_by})
    webhooks.emit(db, till.tenant_id, "sale.completed", {"id": sale.id, "number": sale.number, "total": str(sale.total),
                                                        "currency": data.currency, "branch_id": sale.branch_id,
                                                        "sold_at": sale.sold_at})
    return sale, None
