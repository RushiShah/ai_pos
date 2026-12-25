"""Recording money. Nothing counts as received until it is confirmed."""
import secrets
from decimal import Decimal, InvalidOperation
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.reference import minor_units
from app.payments.models import Authorisation, GiftCard, Payment, Refund, ValueEntry
from app.returns.models import Return
from app.sales.models import Sale
from app.settings_ import registry, service as settings
from app.tenants.models import Tenant

NAMES = {"cash": "Cash", "card": "Card", "qr": "QR / UPI", "bank": "Bank transfer", "gift_card": "Gift card",
         "credit": "Customer credit", "terminal": "Card terminal (simulated)", "exchange": "Exchange", "online": "Paid online"}
AUTHORISED = ("terminal", "gift_card", "credit", "exchange")


def _check_names(db, ctx, value: list[str]) -> None:
    if len(value) > 20 or len(set(value)) != len(value) or any(not m.strip() or len(m) > 50 for m in value):
        raise AppError(422, "validation_error", "List up to 20 different payment methods")


registry.define("payments.methods", list[str], ["cash", "card"], ["tenant", "branch"], check=_check_names)
registry.define("payments.require_reference", list[str], [], ["tenant"], check=_check_names)
registry.define("payments.fees", dict[str, str], {}, ["tenant"],
                check=lambda db, ctx, value: _check_fees(value))


def _check_fees(value: dict) -> None:
    try:
        fine = all(0 <= Decimal(fee) <= 100 for fee in value.values())
    except InvalidOperation:
        fine = False
    if not fine:
        raise AppError(422, "validation_error", "A fee is a percentage from 0 to 100")


def money(db: Session, tenant_id, value: Decimal) -> str:
    places = minor_units(db.get(Tenant, tenant_id).currency)
    return f"{value:.{places}f}"


def methods(db: Session, branch_id) -> list[dict]:
    needs = settings.get(db, "payments.require_reference")
    return [{"key": m, "name": NAMES.get(m, m), "needs_reference": m in needs}
            for m in settings.get(db, "payments.methods", branch_id=branch_id)]


def enabled(db: Session, branch_id, method: str) -> bool:
    # an exchange is only ever created by the server, out of a return
    return method == "exchange" or method in settings.get(db, "payments.methods", branch_id=branch_id)


def lock(db: Session, id) -> None:
    db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(str(id), 0))))


def receive(db: Session, tenant_id, *, id=None, method: str, amount: Decimal, branch_id, received_by,
            register_id=None, reference="", sale_id=None, document_id=None, account_id=None,
            shift_id="open") -> Payment:
    """`shift_id` "open" means whichever shift is open on the register that took the money."""
    if shift_id == "open":
        from app.shifts import service as shifts  # it reports on payments, so imports this module

        shift = register_id and shifts.current(db, register_id)
        shift_id = shift.id if shift else None
    rate = Decimal(str(settings.get(db, "payments.fees").get(method, 0)))
    places = minor_units(db.get(Tenant, tenant_id).currency)
    row = Payment(tenant_id=tenant_id, method=method, amount=amount, branch_id=branch_id,
                  register_id=register_id, received_by=received_by, reference=reference, sale_id=sale_id,
                  document_id=document_id, account_id=account_id, shift_id=shift_id,
                  fee=(amount * rate / 100).quantize(Decimal(1).scaleb(-places)), **({"id": id} if id else {}))
    db.add(row)
    db.flush()
    return row


def paid(db: Session, *, sale_id=None, document_id=None) -> Decimal:
    where = Payment.sale_id == sale_id if sale_id else Payment.document_id == document_id
    return db.scalar(select(func.coalesce(func.sum(Payment.amount), 0)).where(where))


def paid_by_sale(db: Session, sale_ids: list) -> dict:
    rows = db.execute(select(Payment.sale_id, func.sum(Payment.amount))
                      .where(Payment.sale_id.in_(sale_ids)).group_by(Payment.sale_id))
    return dict(rows.all())


def covered_by_sale(db: Session, sale_ids: list) -> dict:
    """How much of each sale is settled: money in, less money back, plus the value of goods returned."""
    covered = {id: Decimal(0) for id in sale_ids}
    for model, value, sign in ((Payment, Payment.amount, 1), (Refund, Refund.amount, -1), (Return, Return.total, 1)):
        rows = db.execute(select(model.sale_id, func.sum(value)).where(model.sale_id.in_(sale_ids))
                          .group_by(model.sale_id))
        for id, total in rows:
            covered[id] += sign * total
    return covered


def unpaid():
    """A condition on Sale: money is still owed for it."""
    def total_of(model, column):
        return (select(func.coalesce(func.sum(column), 0)).where(model.sale_id == Sale.id)
                .correlate(Sale).scalar_subquery())

    return Sale.total > (total_of(Payment, Payment.amount) - total_of(Refund, Refund.amount)
                         + total_of(Return, Return.total))


def owed(db: Session, sale) -> Decimal:
    return max(sale.total - covered_by_sale(db, [sale.id])[sale.id], Decimal(0))


def attach_deposits(db: Session, document_id: UUID, sale_id: UUID) -> None:
    db.execute(update(Payment).where(Payment.document_id == document_id, Payment.sale_id.is_(None))
               .values(sale_id=sale_id))


# --- gift cards and customer credit ---

def value_of(db: Session, account_id) -> Decimal:
    return db.scalar(select(func.coalesce(func.sum(ValueEntry.amount), 0))
                     .where(ValueEntry.account_id == account_id))


def add_value(db: Session, tenant_id, account_id, amount: Decimal, source_id) -> None:
    db.add(ValueEntry(tenant_id=tenant_id, account_id=account_id, amount=amount, source_id=source_id))
    db.flush()


def card_by_code(db: Session, code: str) -> GiftCard | None:
    return db.scalar(select(GiftCard).where(GiftCard.code == code.strip().upper()))


def new_code() -> str:
    letters = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # nothing that reads as something else
    return "".join(secrets.choice(letters) for _ in range(12))


def reverse(db: Session, auth: Authorisation) -> None:
    if auth.status == "used":
        raise AppError(409, "already_used", "That payment is already on a sale")
    if auth.status == "approved" and auth.account_id:
        add_value(db, auth.tenant_id, auth.account_id, auth.amount, auth.id)
    auth.status = "reversed"
