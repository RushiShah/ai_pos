"""What can still come back from a sale, what it is worth, and where the money and goods go."""
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal
from types import SimpleNamespace
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.catalog.models import Product
from app.core.errors import AppError
from app.core.model import now
from app.customers import service as loyalty
from app.core.reference import minor_units
from app.org.models import Warehouse
from app.payments import service as payments
from app.payments.models import Authorisation, GiftCard, Payment, Refund, ValueEntry
from app.returns.models import Return, ReturnLine
from app.sales.models import Sale
from app.settings_ import registry, service as settings
from app.stock.models import StockMovement
from app.tax.engine import calculate, share
from app.tenants.models import Tenant

registry.define("returns.window_days", int, 30, ["tenant"],
                check=lambda db, ctx, value: _not_negative(value))
# without the refund permission, a cashier may take back up to this much on their own
registry.define("returns.cashier_limit", str, "0", ["tenant"], check=lambda db, ctx, value: _not_negative(value))


def _not_negative(value) -> None:
    try:
        fine = Decimal(value) >= 0
    except ArithmeticError:
        fine = False
    if not fine:
        raise AppError(422, "validation_error", "Enter a number that is not below zero")


def plain(value: Decimal) -> str:
    return f"{value.normalize():f}"


def line_values(db: Session, sale: Sale) -> list[Decimal]:
    """Each line's share of what the sale actually came to, after every discount, tax and rounding."""
    data = sale.payload
    options = data["options"]
    try:
        grosses = [line.gross for line in calculate(
            data["lines"], inclusive=options["inclusive"], rounding=options["rounding"], level=options["level"],
            minor_units=options["minor_units"], order_discount=Decimal(data.get("order_discount", "0"))).lines]
    except ValueError:
        raise AppError(422, "validation_error", "This sale's figures do not add up. Refund it by hand.") from None
    return shares(sale, grosses)


def shares(sale: Sale, grosses: list[Decimal]) -> list[Decimal]:
    return share(sale.total, grosses, Decimal(1).scaleb(-sale.payload["options"]["minor_units"]))


def returned_so_far(db: Session, sale_id: UUID) -> dict[int, Decimal]:
    rows = db.execute(select(ReturnLine.line, func.sum(ReturnLine.quantity))
                      .join(Return, Return.id == ReturnLine.return_id)
                      .where(Return.sale_id == sale_id).group_by(ReturnLine.line))
    return dict(rows.all())


def price(db: Session, sale: Sale, wanted: list) -> list[tuple[int, Decimal, Decimal]]:
    """(line, quantity, value) for each line asked for."""
    lines, values, before = sale.payload["lines"], line_values(db, sale), returned_so_far(db, sale.id)
    unit = Decimal(1).scaleb(-sale.payload["options"]["minor_units"])
    if len({w.line for w in wanted}) != len(wanted) or any(w.line >= len(lines) for w in wanted):
        raise AppError(422, "validation_error", "Choose each line of the sale once")
    priced = []
    for w in wanted:
        sold = Decimal(lines[w.line]["quantity"])
        already = before.get(w.line, Decimal(0))
        product = db.get(Product, UUID(lines[w.line]["product_id"]))
        if not product.returnable:
            raise AppError(422, "not_returnable", f"{lines[w.line]['name']} cannot be returned")
        if already + w.quantity > sold:
            raise AppError(422, "too_many", f"Only {plain(sold - already)} of {lines[w.line]['name']} can come back")

        # cumulative, so returning a line bit by bit adds up to exactly the whole line
        def upto(quantity):
            return (values[w.line] * quantity / sold).quantize(unit, ROUND_HALF_UP)

        priced.append((w.line, w.quantity, upto(already + w.quantity) - upto(already)))
    return priced


def received(db: Session, sale_id: UUID) -> dict[str, Decimal]:
    """Money still held for the sale, by the method it came in."""
    held: dict[str, Decimal] = {}
    for model, sign in ((Payment, 1), (Refund, -1)):
        for method, total in db.execute(select(model.method, func.sum(model.amount))
                                        .where(model.sale_id == sale_id).group_by(model.method)):
            held[method] = held.get(method, Decimal(0)) + sign * total
    return held


def money_back(db: Session, sale: Sale, value: Decimal) -> tuple[Decimal, Decimal]:
    """(cancelled from what is still owed, to be handed back)."""
    offset = min(value, payments.owed(db, sale))
    held = max(sum(received(db, sale.id).values(), Decimal(0)), Decimal(0))
    return offset, min(value - offset, held)


def suggest(db: Session, sale: Sale, money: Decimal) -> list[tuple[str, Decimal]]:
    """Back the way it was paid; anything that cannot go that way, in cash."""
    out, left = [], money
    for method, held in sorted(received(db, sale.id).items()):
        part = min(left, held)
        if part > 0 and method != "exchange":
            out.append((method, part))
            left -= part
    if left > 0:
        cash = next((i for i, (method, _) in enumerate(out) if method == "cash"), None)
        if cash is None:
            out.append(("cash", left))
        else:
            out[cash] = ("cash", out[cash][1] + left)
    return out


def window_closed(db: Session, sale: Sale) -> bool:
    days = settings.get(db, "returns.window_days")
    return bool(days) and now() - sale.sold_at > timedelta(days=days)


def warehouse_for(db: Session, tenant_id, branch_id: UUID, purpose: str) -> Warehouse | None:
    payments.lock(db, f"{branch_id}:{purpose}")
    found = db.scalar(select(Warehouse).where(Warehouse.branch_id == branch_id, Warehouse.purpose == purpose,
                                              Warehouse.archived_at.is_(None)).order_by(Warehouse.id).limit(1))
    if found or purpose != "quarantine":
        return found
    row = Warehouse(tenant_id=tenant_id, branch_id=branch_id, name="Quarantine", purpose=purpose)
    db.add(row)
    db.flush()
    return row


def _from_batches(db: Session, sale_id: UUID, product_id: UUID, amount: Decimal) -> list:
    """Back into the batches the sale took from, so a recall still finds the goods."""
    taken = db.execute(select(StockMovement.batch_id, -func.sum(StockMovement.quantity)).where(
        StockMovement.source_id == sale_id, StockMovement.product_id == product_id,
        StockMovement.batch_id.is_not(None)).group_by(StockMovement.batch_id))
    parts, left = [], amount
    for batch_id, sold in taken:
        part = min(sold, left)
        if part > 0:
            parts.append((batch_id, part))
            left -= part
    return [*parts, (None, left)] if left > 0 else parts


def stock_back(db: Session, tenant_id, actor_id, branch_id, note: str, record_id, line: dict, quantity: Decimal,
               disposition: str, sale_id: UUID) -> None:
    from app.sales.ingest import _deductions
    from app.stock import service as stock

    if disposition == "none":
        return
    warehouse = warehouse_for(db, tenant_id, branch_id, "quarantine" if disposition == "quarantine" else "sellable")
    if warehouse is None:
        return
    sold = SimpleNamespace(product_id=UUID(line["product_id"]), quantity=quantity,
                           choices=[UUID(c) for c in line.get("choices", [])])
    products = {sold.product_id: db.get(Product, sold.product_id)}
    for product, amount in _deductions(db, SimpleNamespace(lines=[sold]), products):
        amount = amount.quantize(Decimal("0.001"))
        if not product.track_stock or not amount:
            continue
        kinds = ["return", "damage"] if disposition == "damaged" else ["return"]
        for batch_id, part in _from_batches(db, sale_id, product.id, amount):
            for kind in kinds:  # damaged goods are booked in and straight out again, so both show
                stock.record(db, tenant_id, actor_id, product.id, warehouse.id, kind, part, note,
                             source=("return", record_id), allow_negative=True, batch_id=batch_id, pick=False)


def give_value(db: Session, tenant_id, sale: Sale, method: str, amount: Decimal, refund_id) -> None:
    """Put a refund onto a customer's credit or a gift card."""
    if method == "credit":
        if sale.customer_id is None:
            raise AppError(422, "validation_error", "Credit needs a named customer on the sale")
        account = loyalty.resolve(db, sale.customer_id).id
        payments.lock(db, account)
        payments.add_value(db, tenant_id, account, amount, refund_id)
        return
    if method != "gift_card":
        return
    used = db.scalar(select(Authorisation.account_id).where(
        Authorisation.sale_id == sale.id, Authorisation.method == "gift_card").limit(1))
    card = db.get(GiftCard, used) if used else None
    if card is None:
        card = GiftCard(tenant_id=tenant_id, code=payments.new_code())
        db.add(card)
        db.flush()
    payments.lock(db, card.id)
    payments.add_value(db, tenant_id, card.id, amount, refund_id)


def next_number(db: Session, tenant_id) -> tuple[int, str]:
    payments.lock(db, f"{tenant_id}:credit-note")
    sequence = db.scalar(select(func.coalesce(func.max(Return.sequence), 0))) + 1
    return sequence, f"{settings.get(db, 'numbering.credit_note_prefix') or 'CN'}-{sequence:06d}"


def credit_note(db: Session, row: Return, sale: Sale) -> str:
    tenant = db.get(Tenant, row.tenant_id)
    money = lambda value: payments.money(db, row.tenant_id, value)  # noqa: E731
    lines = db.scalars(select(ReturnLine).where(ReturnLine.return_id == row.id).order_by(ReturnLine.line))
    refunds = db.scalars(select(Refund).where(Refund.return_id == row.id).order_by(Refund.method)).all()
    # read back rather than remembered, so a resent return and a reprint still name the card
    cards = db.scalars(select(GiftCard.code).join(ValueEntry, ValueEntry.account_id == GiftCard.id)
                       .where(ValueEntry.source_id.in_([r.id for r in refunds])))
    return "\n".join(filter(None, [
        tenant.branding.get("receipt_header") or tenant.name, f"Credit note {row.number}",
        f"For receipt {sale.number}", *(f"{plain(l.quantity)} x {l.name}: {money(l.amount)}" for l in lines),
        f"Total returned {sale.currency} {money(row.total)}",
        *(f"Refunded by {payments.NAMES.get(r.method, r.method)}: {money(r.amount)}" for r in refunds),
        *(f"Gift card {code}" for code in cards),
        f"Reason: {row.reason}",
    ]))


def history(db: Session, sale: Sale) -> list[dict]:
    money = lambda value: payments.money(db, sale.tenant_id, value)  # noqa: E731
    rows = db.scalars(select(Return).where(Return.sale_id == sale.id).order_by(Return.sequence))
    return [{"id": r.id, "number": r.number, "at": r.created_at, "total": money(r.total), "reason": r.reason,
             "text": credit_note(db, r, sale)} for r in rows]


def places(db: Session, tenant_id) -> int:
    return minor_units(db.get(Tenant, tenant_id).currency)
