from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import or_, select

from app.access import service as access
from app.audit import service as audit
from app.auth import service as auth
from app.core import ratelimit
from app.core.db import session_scope
from app.core.errors import AppError, not_found
from app.core.types import Money, Quantity
from app.customers import service as loyalty
from app.customers.models import Customer
from app.payments import service as payments
from app.payments.models import Authorisation, Payment, Refund
from app.payments.router import till_guard
from app.pos import devices
from app.returns import service
from app.returns.models import Return, ReturnLine
from app.sales import ingest
from app.sales.documents import _document
from app.sales.models import Sale, SalesDocument
from app.sales.schemas import SaleIn
from app.settings_ import service as settings
from app.shifts import service as shifts
from app.staff import service as staff

router = APIRouter(tags=["returns"])


class Wanted(BaseModel):
    line: int = Field(ge=0, lt=500)
    quantity: Quantity
    disposition: Literal["stock", "quarantine", "damaged", "none"] = "stock"


class RefundIn(BaseModel):
    method: str = Field(min_length=1, max_length=50)
    amount: Money = Field(gt=0)
    reference: str = Field("", max_length=100)


class Approval(BaseModel):
    cashier_id: UUID
    approved_by: UUID | None = None
    pin: str = Field("", max_length=12)


class Quote(BaseModel):
    sale_id: UUID
    cashier_id: UUID
    lines: list[Wanted] = Field(min_length=1, max_length=500)


class ReturnIn(Approval):
    id: UUID
    sale_id: UUID
    reason: str = Field(min_length=1, max_length=300)
    lines: list[Wanted] = Field(min_length=1, max_length=500)
    refunds: list[RefundIn] = Field(max_length=10)
    sale: SaleIn | None = None  # the new goods, when this is an exchange


def _live(till: devices.Till) -> None:
    if till.revoked:
        raise AppError(401, "device_revoked", "This till has been switched off by an administrator")


def _sale(db, sale_id: UUID) -> Sale:
    sale = db.get(Sale, sale_id)
    if sale is None:
        raise not_found()
    return sale


def _may_refund(db, till, user_id) -> bool:
    return ingest.may(db, till.tenant_id, user_id, "sales.refund", access.Scope("register", till.register_id))


def _approve(db, till: devices.Till, data: Approval, reasons: list[str]) -> UUID | None:
    """Who allowed it, when the cashier may not do this alone."""
    if not reasons or _may_refund(db, till, data.cashier_id):
        return None
    needed = AppError(403, "approval_needed", f"A manager must approve this: {', '.join(reasons)}")
    if not data.approved_by or not data.pin or not _may_refund(db, till, data.approved_by):
        raise needed
    key = f"approve:{till.device_id}:{data.approved_by}"
    ratelimit.hit(key, 5, code="locked")
    if not auth.check_till_pin(db, data.approved_by, data.pin):
        raise AppError(403, "wrong_pin", "That PIN is not right")
    ratelimit.clear(key)
    return data.approved_by


def _over_limit(db, value: Decimal) -> list[str]:
    return ["the amount"] if value > Decimal(settings.get(db, "returns.cashier_limit")) else []


@router.get("/pos/returns/search")
def search(q: str, till: devices.Till = Depends(devices.identify)):
    _live(till)
    q = q.strip()
    if len(q) < 3:
        return []
    with session_scope(till.tenant_id) as db:
        like = f"%{q.replace(chr(92), '').replace('%', '').replace('_', '')}%"
        rows = db.scalars(select(Sale).outerjoin(Customer, Customer.id == Sale.customer_id)
                          .where(or_(Sale.number.ilike(like), Customer.name.ilike(like), Customer.phone.ilike(like)))
                          .order_by(Sale.sold_at.desc()).limit(20))
        return [{"id": s.id, "number": s.number, "sold_at": s.sold_at, "currency": s.currency,
                 "total": payments.money(db, till.tenant_id, s.total),
                 "customer": (s.payload["customer"] or {}).get("name") or None} for s in rows]


@router.get("/pos/returns/sale/{ref}")
def lookup(ref: str, till: devices.Till = Depends(devices.identify)):
    """By receipt number or id."""
    _live(till)
    with session_scope(till.tenant_id) as db:
        sale = db.scalar(select(Sale).where(Sale.number == ref).order_by(Sale.sold_at.desc()).limit(1))
        if sale is None:
            try:
                sale = db.get(Sale, UUID(ref))
            except ValueError:
                pass
        if sale is None:
            raise not_found()
        money = lambda value: payments.money(db, till.tenant_id, value)  # noqa: E731
        before, values = service.returned_so_far(db, sale.id), service.line_values(db, sale)
        lines = []
        for i, line in enumerate(sale.payload["lines"]):
            product = db.get(service.Product, UUID(line["product_id"]))
            sold, back = Decimal(line["quantity"]), before.get(i, Decimal(0))
            lines.append({"line": i, "name": line["name"], "quantity": service.plain(sold),
                          "returned": service.plain(back), "value": money(values[i]),
                          "returnable": service.plain(sold - back) if product.returnable else "0",
                          "not_returnable": not product.returnable})
        return {"id": sale.id, "number": sale.number, "sold_at": sale.sold_at, "currency": sale.currency,
                "customer": (sale.payload["customer"] or {}).get("name") or None,
                "has_customer": sale.customer_id is not None, "owed": money(payments.owed(db, sale)),
                "paid": [{"method": m, "amount": money(a)} for m, a in sorted(service.received(db, sale.id).items())
                         if a > 0],
                "window_closed": service.window_closed(db, sale), "lines": lines}


@router.post("/pos/returns/quote")
def quote(data: Quote, till: devices.Till = Depends(devices.identify)):
    with session_scope(till.tenant_id) as db:
        till_guard(db, till, data.cashier_id)
        sale = _sale(db, data.sale_id)
        value = sum((v for _, _, v in service.price(db, sale, data.lines)), Decimal(0))
        offset, money = service.money_back(db, sale, value)
        shown = lambda amount: payments.money(db, till.tenant_id, amount)  # noqa: E731
        reasons = _over_limit(db, value) + (["the return window has passed"] if service.window_closed(db, sale) else [])
        return {"value": shown(value), "offset": shown(offset), "money": shown(money),
                "suggested": [{"method": m, "amount": shown(a)} for m, a in service.suggest(db, sale, money)],
                "approval_needed": bool(reasons) and not _may_refund(db, till, data.cashier_id)}


def _other_way(db, sale: Sale, refunds: list[RefundIn]) -> bool:
    """Money leaving by a way it did not come in. Credit, a gift card or an exchange stays in the shop."""
    held = service.received(db, sale.id)
    asked: dict[str, Decimal] = {}
    for r in refunds:
        asked[r.method] = asked.get(r.method, Decimal(0)) + r.amount
    return any(amount > held.get(method, 0) for method, amount in asked.items()
               if method not in ("credit", "gift_card", "exchange"))


def _check_exchange(data: ReturnIn) -> Decimal | None:
    given = [r for r in data.refunds if r.method == "exchange"]
    if not data.sale:
        if given:
            raise AppError(422, "validation_error", "An exchange needs the new goods")
        return None
    used = [p for p in data.sale.payments if p.method == "exchange"]
    paid = sum((p.amount for p in data.sale.payments), Decimal(0))
    cash = sum((p.amount for p in data.sale.payments if p.method == "cash"), Decimal(0))
    if (len(given) != 1 or len(used) != 1 or used[0].amount != given[0].amount or paid != data.sale.totals.payable
            or cash > data.sale.tendered or data.sale.cashier_id != data.cashier_id or data.sale.document_id):
        raise AppError(422, "validation_error", "The exchange does not add up")
    return given[0].amount


def _result(db, row: Return, sale: Sale) -> dict:
    new = row.exchange_sale_id and db.get(Sale, row.exchange_sale_id)
    return {"id": row.id, "number": row.number, "total": payments.money(db, row.tenant_id, row.total),
            "text": service.credit_note(db, row, sale),
            "sale": new and {"id": new.id, "number": new.number, "flags": new.flags}}


@router.post("/pos/returns")
def take_back(data: ReturnIn, till: devices.Till = Depends(devices.identify)):
    with session_scope(till.tenant_id) as db:
        register = till_guard(db, till, data.cashier_id)
        payments.lock(db, data.sale_id)  # one return of a sale at a time
        sale = _sale(db, data.sale_id)
        if earlier := db.scalar(select(Return).where(Return.id == data.id)):
            if earlier.sale_id != sale.id:
                raise AppError(409, "id_used", "That return ID was already used for another sale")
            return _result(db, earlier, sale)
        priced = service.price(db, sale, data.lines)
        value = sum((v for _, _, v in priced), Decimal(0))
        offset, money = service.money_back(db, sale, value)
        if sum((r.amount for r in data.refunds), Decimal(0)) != money:
            raise AppError(422, "validation_error",
                           f"The refund must come to {payments.money(db, till.tenant_id, money)}")
        exchanged = _check_exchange(data)
        held = service.received(db, sale.id)
        for r in data.refunds:
            if r.method == "terminal" and r.amount > held.get("terminal", 0):
                raise AppError(422, "validation_error", "The terminal can only refund what it took")
            if (r.method not in ("cash", "credit", "gift_card", "exchange") and r.method not in held
                    and not payments.enabled(db, register.branch_id, r.method)):
                raise AppError(422, "validation_error", "That payment method cannot be used here")
        reasons = _over_limit(db, value)
        if _other_way(db, sale, data.refunds):
            reasons.append("the money goes back another way")
        if service.window_closed(db, sale):
            reasons.append("the return window has passed")
        approver = _approve(db, till, data, reasons)

        shift = shifts.current(db, till.register_id)
        sequence, number = service.next_number(db, till.tenant_id)
        row = Return(id=data.id, tenant_id=till.tenant_id, branch_id=register.branch_id, register_id=register.id,
                     sale_id=sale.id, sequence=sequence, number=number, cashier_id=data.cashier_id,
                     approved_by=approver, shift_id=shift and shift.id, total=value, reason=data.reason,
                     exchange_sale_id=data.sale.id if data.sale else None)
        db.add(row)
        db.flush()
        dispositions = {w.line: w.disposition for w in data.lines}
        for line, quantity, amount in priced:
            sold = sale.payload["lines"][line]
            db.add(ReturnLine(tenant_id=till.tenant_id, return_id=row.id, line=line,
                              product_id=UUID(sold["product_id"]), name=sold["name"], quantity=quantity,
                              amount=amount, disposition=dispositions[line]))
            service.stock_back(db, till.tenant_id, data.cashier_id, register.branch_id, f"Return {number}", row.id,
                               sold, quantity, dispositions[line], sale.id)
        for r in data.refunds:
            refund = Refund(tenant_id=till.tenant_id, branch_id=register.branch_id, register_id=register.id,
                            shift_id=shift and shift.id, made_by=data.cashier_id, method=r.method,
                            amount=r.amount, reference=r.reference, return_id=row.id, sale_id=sale.id)
            db.add(refund)
            db.flush()
            service.give_value(db, till.tenant_id, sale, r.method, r.amount, refund.id)
        db.flush()
        loyalty.take_back(db, sale, row.id)
        staff.take_back(db, sale, row.id)
        audit.record(db, tenant_id=till.tenant_id, actor_id=data.cashier_id, action="sale.return",
                     entity_type="sale", entity_id=sale.id,
                     after={"number": number, "total": str(value), "approved_by": approver, "reason": data.reason})
        if data.sale:
            db.add(Authorisation(id=data.id, tenant_id=till.tenant_id, device_id=till.device_id, method="exchange",
                                 amount=exchanged, status="approved"))
            db.flush()
            next(p for p in data.sale.payments if p.method == "exchange").authorisation_id = data.id
            new, conflict = ingest.ingest(db, till, data.sale)
            if conflict:
                raise AppError(409, "sale_conflict", conflict)
            db.flush()
        return _result(db, row, sale)


@router.post("/pos/documents/{id}/refund")
def cancel_order(id: UUID, data: Approval, till: devices.Till = Depends(devices.identify)):
    """Cancel an order and give its deposit back the way it was paid."""
    with session_scope(till.tenant_id) as db:
        register = till_guard(db, till, data.cashier_id)
        row = db.get(SalesDocument, id, with_for_update=True)
        if row is None or row.branch_id != register.branch_id:
            raise not_found()
        if row.status == "cancelled":
            return _document(db, row)
        if row.status != "open":
            raise AppError(409, "not_open", "Only an open quote or order can be cancelled")
        held = db.execute(select(Payment.method, Payment.amount).where(Payment.document_id == id)).all()
        total = sum((amount for _, amount in held), Decimal(0))
        approver = _approve(db, till, data, _over_limit(db, total)) if total else None
        shift = shifts.current(db, till.register_id)
        for method, amount in held:
            db.add(Refund(tenant_id=till.tenant_id, branch_id=register.branch_id, register_id=register.id,
                          shift_id=shift and shift.id, made_by=data.cashier_id, method=method, amount=amount,
                          document_id=id))
        row.status = "cancelled"
        audit.record(db, tenant_id=till.tenant_id, actor_id=data.cashier_id, action="document.refund",
                     entity_type="sales_document", entity_id=id,
                     after={"refunded": str(total), "approved_by": approver})
        db.flush()
        return _document(db, row)
